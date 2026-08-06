"""Brain — the model interface for Sparrow.

Single responsibility: talk to the model server (Ollama or llama-server,
any OpenAI-compatible endpoint) over HTTP. No model logic here; the
Planner/Personality modules own what gets sent. Streaming is supported
for the interactive path; v0.1 CLI uses non-streaming first.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from .config import BrainConfig
from .logging_ import SparrowLogger


class BrainError(Exception):
    """Raised when the model server is unreachable or misbehaves."""


@dataclass
class ChatResult:
    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    seconds: float
    stopped: str | None = None


class Brain:
    def __init__(self, config: BrainConfig, logger: SparrowLogger | None = None) -> None:
        self.cfg = config
        self.log = logger

    def ping(self, timeout: float = 5.0) -> bool:
        """Check the model server is reachable (does not load the model)."""
        try:
            with urllib.request.urlopen(
                self.cfg.endpoint.rstrip("/") + "/models",
                timeout=timeout,
            ) as resp:
                return resp.status == 200
        except (urllib.error.URLError, OSError):
            return False

    def chat(
        self,
        messages: list[dict],
        temperature: float | None = None,
        max_tokens: int | None = None,
        timeout: float | None = None,
    ) -> ChatResult:
        """Non-streaming chat completion against the OpenAI-compatible API."""
        payload: dict = {
            "model": self.cfg.model,
            "messages": messages,
            "temperature": temperature if temperature is not None else self.cfg.temperature,
            "stream": False,
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens

        start = time.monotonic()
        body = json.dumps(payload).encode()
        request = urllib.request.Request(
            self.cfg.endpoint.rstrip("/") + "/chat/completions",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout or self.cfg.timeout) as resp:
                data = json.loads(resp.read())
        except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
            raise BrainError(f"model request failed: {exc}") from exc

        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as exc:
            raise BrainError(f"malformed response from model server: {data!r:.200}") from exc

        usage = data.get("usage", {})
        result = ChatResult(
            text=text,
            model=data.get("model", self.cfg.model),
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            seconds=time.monotonic() - start,
        )
        if self.log is not None:
            self.log.timing(
                "brain.chat",
                result.seconds,
                model=self.cfg.model,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
            )
        return result

    def chat_stream(self, messages: list[dict], timeout: float | None = None):
        """Streaming chat completion (SSE). Yields text deltas."""
        payload = {
            "model": self.cfg.model,
            "messages": messages,
            "temperature": self.cfg.temperature,
            "stream": True,
        }
        body = json.dumps(payload).encode()
        request = urllib.request.Request(
            self.cfg.endpoint.rstrip("/") + "/chat/completions",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout or self.cfg.timeout) as resp:
                for raw in resp:
                    line = raw.decode().strip()
                    if not line.startswith("data: "):
                        continue
                    if line == "data: [DONE]":
                        break
                    try:
                        chunk = json.loads(line[6:])
                        delta = chunk["choices"][0]["delta"].get("content", "")
                    except (KeyError, json.JSONDecodeError):
                        continue
                    if delta:
                        yield delta
        except (urllib.error.URLError, OSError) as exc:
            raise BrainError(f"stream failed: {exc}") from exc