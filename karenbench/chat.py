"""OpenAI-compatible chat client. Stdlib only, so a clone can run offline."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass


class ChatError(RuntimeError):
    pass


@dataclass(frozen=True)
class ChatClient:
    base_url: str
    api_key: str
    model: str
    timeout: float = 60.0

    def complete(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.0,
        max_tokens: int = 800,
    ) -> str:
        if not self.api_key.strip():
            raise ChatError("missing API key")
        url = self.base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": self.model,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "messages": messages,
        }
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=body,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    raw = response.read().decode("utf-8")
                return _content(raw)
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")[:500]
                last_error = ChatError(f"HTTP {exc.code} from {url}: {detail}")
                if exc.code not in {429, 500, 502, 503} or attempt == 1:
                    raise last_error from exc
            except urllib.error.URLError as exc:
                last_error = ChatError(f"request to {url} failed: {exc.reason}")
                if attempt == 1:
                    raise last_error from exc
            time.sleep(1.0)
        raise ChatError(f"request to {url} failed") from last_error


def _content(raw: str) -> str:
    try:
        data = json.loads(raw)
        content = data["choices"][0]["message"]["content"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
        raise ChatError(f"unexpected chat response: {raw[:300]}") from exc
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, dict):
                parts.append(str(part.get("text", "")))
            elif isinstance(part, str):
                parts.append(part)
        return "".join(parts)
    raise ChatError(f"unexpected message content: {raw[:300]}")
