from openexec.ai.json_utils import JSONPipeline
import json
import os
from pathlib import Path
from typing import Any, Dict

DEFAULT_SETTINGS_FILENAME = "settings.json"


def resolve_settings_path(settings_path: str | None = None) -> Path:
    """Locate the settings file. Order: explicit argument, then
    $OPENEXEC_SETTINGS_PATH, then ./settings.json.

    The env var exists because the default is relative to the process working
    directory. That is fine for the CLI, which is always run from the repo
    root, but under systemd the working directory is whatever the unit file
    says -- and getting it wrong drops every agent into fallback mode with no
    error reaching the caller.
    """
    return Path(
        settings_path
        or os.environ.get("OPENEXEC_SETTINGS_PATH")
        or DEFAULT_SETTINGS_FILENAME
    )


class AIClient:
    """Wrapper for LLM API calls using an abstract provider pattern.

    The client manages the 4-layer JSON robustness pipeline, delegating raw API
    calls to a configured BaseProvider instance.
    """

    # Runtime overrides for settings.json values (e.g. seed, temperature_override),
    # set once by the CLI. Class-level because AIClient() is instantiated all over
    # the codebase with no arguments.
    runtime_overrides: Dict[str, Any] = {}

    def __init__(self, provider: Any | None = None, settings_path: str | None = None):
        if provider is not None:
            self.provider = provider
        else:
            from openexec.ai.ollama_provider import OllamaProvider
            settings = self._load_settings(settings_path)
            ai_config = {**settings.get("ai", {}), **AIClient.runtime_overrides}
            self.provider = OllamaProvider(ai_config)
        self._pipeline = JSONPipeline()

    def _load_settings(self, settings_path: str | None = None) -> Dict[str, Any]:
        path = resolve_settings_path(settings_path)
        if not path.exists():
            raise FileNotFoundError(f"Settings file not found: {path}")
        with open(path) as f:
            return json.load(f)

    def complete(
        self,
        prompt: str,
        system_prompt: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> str:
        """Delegates completion to the configured provider."""
        return self.provider.complete(
            prompt=prompt,
            system_prompt=system_prompt,
            max_tokens=max_tokens,
            temperature=temperature
        )

    def complete_json(
        self,
        prompt: str,
        system_prompt: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> Dict[str, Any]:
        """Delegates JSON completion to the configured provider and runs parsing."""
        raw_response = self.provider.complete(
            prompt=prompt,
            system_prompt=system_prompt,
            max_tokens=max_tokens,
            temperature=temperature
        )
        return self._pipeline.parse(
            raw_response,
            system_prompt=system_prompt,
            correct_fn=self.provider._self_correct,
        )

    def complete_json_with_retry(
        self,
        prompt: str,
        system_prompt: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        max_attempts: int = 2,
    ) -> Dict[str, Any]:
        """Delegates JSON completion with explicit retry control."""
        raw_response = self.provider.complete(
            prompt=prompt,
            system_prompt=system_prompt,
            max_tokens=max_tokens,
            temperature=temperature
        )
        return self._pipeline.parse(
            raw_response,
            system_prompt=system_prompt,
            max_correction_attempts=max_attempts - 1,
            correct_fn=self.provider._self_correct,
        )
