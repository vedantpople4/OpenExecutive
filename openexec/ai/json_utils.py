"""Shared JSON parsing pipeline for robust LLM response handling."""

import json
import re
from typing import Any, Dict, Optional

from openexec.ai.errors import UnreadableAnswer

# Prose before the JSON. It can hold a flat array, such as "[1]" or "[note]".
_PROSE = re.compile(r'''(?:[^\[{]|\[(?:"(?:\\.|[^"\\])*"|[^\[\]{}"])*\])*''', re.S)

# A comment is here because an apostrophe in it does not start a string. An
# unclosed string goes to the end of the text, so a cut reply needs one pass.
_STRING_OR_COMMENT = re.compile(
    r'''"(?:\\.|[^"\\])*(?:"|\Z)|'(?:\\.|[^'\\])*(?:'|\Z)|//[^\r\n]*|/\*.*?\*/''', re.S)

# The JSON escapes, and three that models also write: \' and \x41 and a line
# continuation. JSON5 also has \v and \0, but "C:\videos" is a path.
_ESCAPE = re.compile(r'''\\(["'\\/bfnrt\r\n]|u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2})?''')


def _keep_invalid_escapes(text: str) -> str:
    """Double each backslash in a string that does not start a valid escape."""
    return _STRING_OR_COMMENT.sub(
        lambda token: _ESCAPE.sub(lambda m: m[0] if m[1] else r'\\', token[0]), text)


class JSONPipeline:
    """Four-layer JSON extraction: preprocess → json → json5 → self-correct."""

    def __init__(self):
        self._json5 = None  # type: ignore

    @property
    def _json5_module(self):
        if self._json5 is None:
            try:
                import json5 as j5  # type: ignore[import-not-found]
                self._json5 = j5
            except ImportError:
                self._json5 = False
        return self._json5

    def parse(
        self,
        raw_text: str,
        system_prompt: str | None = None,
        max_correction_attempts: int = 1,
        correct_fn=None,
    ) -> Dict[str, Any]:
        """Run the 4-layer JSON extraction pipeline."""
        text = self._preprocess(raw_text)
        parsed = self._decode(text)
        if parsed is not None:
            return parsed

        # Layer 4: self-correction
        if correct_fn is None:
            raise UnreadableAnswer(
                f"Failed to parse LLM response as JSON ({len(raw_text)} characters)."
            )

        broken = text
        for _ in range(max_correction_attempts):
            corrected_text = correct_fn(broken, system_prompt=system_prompt)
            broken = self._preprocess(corrected_text)
            parsed = self._decode(broken)
            if parsed is not None:
                return parsed

        # Callers print this error, and a server log must not keep what the model
        # wrote about a user's question.
        raise UnreadableAnswer(
            f"Failed to parse LLM response as JSON after 4 layers "
            f"(original: {len(raw_text)} characters, last attempt: {len(broken)})."
        )

    def _preprocess(self, text: str) -> str:
        """Layer 1: Find the start of the JSON and remove control characters.

        The callers need an object, so a flat array counts only if nothing else
        is there. Do not try the next bracket after a failed parse. That returns
        an inner object of a cut reply as if it were the full answer.

        Do not repair the JSON here. A text substitution cannot see where a
        string starts and ends, so it also changes the data. JSON5 accepts the
        usual faults.
        """
        start = _PROSE.match(text).end()
        if start == len(text):
            start = max(text.find('['), 0)
        text = text[start:]
        # Keep tab, LF and CR: they are data in a string and white space elsewhere.
        return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', text).strip()

    def _decode(self, text: str) -> Optional[Dict[str, Any]]:
        """Layers 2-3: Parse as JSON, then as JSON5. Ignore text after the value."""
        # Without this check, "3 options" gives the number 3.
        if not text.startswith(('{', '[')):
            return None
        try:
            return json.JSONDecoder(strict=False).raw_decode(text)[0]
        except json.JSONDecodeError:
            pass
        j5 = self._json5_module
        if not j5:
            return None
        try:
            # json5 drops the backslash of an escape that it does not know.
            text = _keep_invalid_escapes(text)
            # json5 rejects these two characters in a string, but JSON permits them.
            text = text.replace('\u2028', r'\u2028').replace('\u2029', r'\u2029')
            data = j5.loads(text, strict=False, consume_trailing=False)
            # json5 reads an escaped emoji as two halves. The json module joins them.
            return json.loads(json.dumps(data))
        except Exception:
            return None
