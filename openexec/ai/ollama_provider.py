from openexec.ai.json_utils import JSONPipeline
from openexec.ai.errors import OutputLimitReached, error_label
from openexec.ai.live_output import OutputListener, current_listener
from openexec.ai.prompts_constants import _CORRECTION_SYSTEM, _CORRECTION_USER
import json
import requests
from typing import Any, Dict, Optional

# A second try cannot repair the API key, the payment, the permission or the model name.
PERMANENT_STATUSES = (401, 402, 403, 404)


class OllamaProvider:
    """Provider for Ollama-compatible LLMs (e.g., Ollama with local models like llama3, gemma, etc.).

    This provider uses the Ollama API at the local machine (default: http://localhost:11434)."""

    def __init__(self, ai_config: Dict[str, Any]):
        self.ai_config = ai_config
        self.base_url = ai_config.get("base_url", "http://localhost:11434")
        self.base_url = self.base_url.rstrip('/')
        self._pipeline = JSONPipeline()

    def complete(self, prompt: str, system_prompt: Optional[str] = None, max_tokens: Optional[int] = None, temperature: Optional[float] = None) -> str:
        """Complete a prompt using the OpenAI-compatible API (LM Studio, Ollama with API compat, etc.)."""
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        # A runtime temperature_override (e.g. from `openexec run --temperature`)
        # beats the per-call value — agents hardcode temperature at every call
        # site, so the provider is the only choke point where an override can win.
        temperature_override = self.ai_config.get("temperature_override")
        if temperature_override is not None:
            resolved_temperature = temperature_override
        elif temperature is not None:
            resolved_temperature = temperature
        else:
            resolved_temperature = self.ai_config.get("temperature", 0.7)

        payload = {
            "model": self.ai_config.get("model", "llama3"),
            "messages": messages,
            "max_tokens": max_tokens if max_tokens is not None else self.ai_config.get("max_tokens", 4096),
            "temperature": resolved_temperature,
        }
        if self.ai_config.get("seed") is not None:
            payload["seed"] = int(self.ai_config["seed"])

        url = f"{self.base_url}/chat/completions"
        headers = {"Content-Type": "application/json"}
        api_key = self.ai_config.get("api_key")
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        max_retries = self.ai_config.get("max_retries", 2)
        timeout = self.ai_config.get("timeout", 120)
        listener = current_listener()
        for attempt in range(max_retries + 1):
            try:
                if listener:
                    content, finish_reason = self._stream_content(url, payload, headers, timeout, listener)
                else:
                    response = requests.post(
                        url, json=payload, headers=headers,
                        timeout=timeout
                    )
                    response.raise_for_status()
                    choice = response.json()["choices"][0]
                    content = choice["message"].get("content")
                    finish_reason = choice.get("finish_reason")
                if finish_reason == "length" and not self._holds_an_object(content or ""):
                    # Do not try again: the same limit cuts the next reply also.
                    raise OutputLimitReached()
                if not content:
                    # reasoning_content (extended thinking) is not an answer.
                    # Surfacing it as content would feed raw reasoning text into
                    # the JSON pipeline as if it were the model's response.
                    raise RuntimeError(
                        "LLM response had no 'content' field (only reasoning/thinking). "
                        f"Model: {self.ai_config.get('model')!r}."
                    )
                return content
            except requests.exceptions.RequestException as e:
                status = getattr(e.response, "status_code", None)
                if attempt < max_retries and status not in PERMANENT_STATUSES:
                    wait = 2 ** attempt
                    import time
                    time.sleep(wait)
                    continue
                raise RuntimeError(
                    f"LLM API call failed after {attempt + 1} attempts: {e}"
                )

    def _holds_an_object(self, text: str) -> bool:
        """True if the JSON object is complete, thus the limit cut only the text after it."""
        return isinstance(self._pipeline._decode(self._pipeline._preprocess(text)), dict)

    def _stream_content(self, url: str, payload: Dict[str, Any], headers: Dict[str, str], timeout: float, listener: OutputListener) -> tuple[str, str | None]:
        """Same request, streamed: report progress to `listener`, return the answer
        and its finish reason.

        `timeout` then limits each silence rather than the whole reply, so a slow
        model that is still writing is no longer cut off.
        """
        thinking = content = ""
        finish_reason = None
        with requests.post(
            url, json={**payload, "stream": True}, headers=headers,
            timeout=timeout, stream=True,
        ) as response:
            response.raise_for_status()
            # Bytes, decoded here: requests assumes Latin-1 for text/* without a charset.
            for line in response.iter_lines():
                if not line.startswith(b"data:"):
                    continue
                data = line[len(b"data:"):].strip()
                if data == b"[DONE]":
                    return content, finish_reason
                chunk = json.loads(data.decode("utf-8"))
                if chunk.get("error"):
                    # The model failed after the 200 was already sent.
                    # Not its message: that can repeat the prompt, and callers print this.
                    error = chunk["error"]
                    code = error.get("code") or error.get("type") if isinstance(error, dict) else None
                    raise requests.exceptions.RequestException(f"LLM stream error: {code or 'no code'}")
                if not chunk.get("choices"):
                    continue
                finish_reason = chunk["choices"][0].get("finish_reason") or finish_reason
                delta = chunk["choices"][0].get("delta") or {}
                if delta.get("content"):
                    content += delta["content"]
                    self._report_progress(listener, "writing", content)
                elif delta.get("reasoning_content") or delta.get("reasoning"):
                    thinking += delta.get("reasoning_content") or delta["reasoning"]
                    self._report_progress(listener, "thinking", thinking)
        raise requests.exceptions.ConnectionError("LLM stream ended before the reply was complete")

    @staticmethod
    def _report_progress(listener: OutputListener, stage: str, text: str) -> None:
        try:
            listener(stage, text)
        except Exception as e:
            # Whoever is watching must not be able to spoil the reply.
            print(f"[WARN] live output listener failed: {error_label(e)}")

    def complete_json(self, prompt: str, system_prompt: Optional[str] = None, max_tokens: Optional[int] = None, temperature: Optional[float] = None) -> Dict[str, Any]:
        """Complete a prompt and parse the response as JSON."""
        # Suppress extended thinking for models like Gemma that output reasoning
        no_thinking_suffix = "\n\nIMPORTANT: Respond immediately with JSON only. No explanations, no thinking process, no markdown fences. Return ONLY valid JSON."
        if system_prompt:
            system_prompt = system_prompt + no_thinking_suffix
        else:
            system_prompt = "You are a helpful assistant. Respond immediately with JSON only. No explanations, no thinking process, no markdown fences. Return ONLY valid JSON."

        raw_response = self.complete(
            prompt=prompt,
            system_prompt=system_prompt,
            max_tokens=max_tokens,
            temperature=temperature
        )
        return self._pipeline.parse(
            raw_response,
            system_prompt=system_prompt,
            correct_fn=self._self_correct,
        )

    def complete_json_with_retry(self, prompt: str, system_prompt: Optional[str] = None, max_tokens: Optional[int] = None, temperature: Optional[float] = None, max_attempts: int = 2) -> Dict[str, Any]:
        """Complete a prompt with retry logic for JSON extraction."""
        no_thinking_suffix = "\n\nIMPORTANT: Output your response as valid JSON only. Do not wrap it in markdown code fences. Do not include any text outside the JSON object. Respond immediately with no thinking."

        # Suppress extended thinking
        if system_prompt:
            system_prompt = system_prompt + no_thinking_suffix
        else:
            system_prompt = "Respond immediately with JSON only. No explanations, no thinking process, no markdown fences."

        enhanced_prompt = prompt + "\n\nIMPORTANT: Output your response as valid JSON only. Do not wrap it in markdown code fences. Do not include any text outside the JSON object."
        raw_response = self.complete(
            prompt=enhanced_prompt,
            system_prompt=system_prompt,
            max_tokens=max_tokens,
            temperature=temperature
        )
        return self._pipeline.parse(
            raw_response,
            system_prompt=system_prompt,
            max_correction_attempts=max_attempts - 1,
            correct_fn=self._self_correct,
        )

    def _self_correct(
        self,
        broken_text: str,
        system_prompt: str | None = None,
    ) -> str:
        user_prompt = _CORRECTION_USER.format(broken_text=broken_text)

        messages = [{"role": "user", "content": user_prompt}]
        if system_prompt:
            messages.insert(0, {"role": "system", "content": _CORRECTION_SYSTEM})
        else:
            messages.insert(0, {"role": "system", "content": _CORRECTION_SYSTEM})

        payload = {
            "model": self.ai_config.get("model", "llama3"),
            "messages": messages,
            "max_tokens": self.ai_config.get("max_tokens", 4096),
            "temperature": 0.0,  # Use 0 temp for correction — deterministic
        }
        if self.ai_config.get("seed") is not None:
            payload["seed"] = int(self.ai_config["seed"])

        url = f"{self.base_url}/chat/completions"
        headers = {"Content-Type": "application/json"}
        api_key = self.ai_config.get("api_key")
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        try:
            response = requests.post(
                url, json=payload, headers=headers,
                timeout=self.ai_config.get("timeout", 120)
            )
            response.raise_for_status()
            result = response.json()
            return result["choices"][0]["message"]["content"].strip()
        except Exception:
            # Self-correction failed — return original for caller to retry
            return broken_text
