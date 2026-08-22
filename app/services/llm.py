"""本地 LLM 封装（Ollama），支持流式输出。"""
from collections.abc import Iterator
from typing import Any

from ollama import Client

from app.core.config import get_settings


class OllamaLLM:
    def __init__(self, settings: Any | None = None) -> None:
        self.settings = settings or get_settings()
        self._client = Client(host=self.settings.ollama_base_url)

    def _messages(self, messages: list[dict], system: str | None) -> list[dict]:
        return ([{"role": "system", "content": system}] if system else []) + messages

    def chat(self, messages: list[dict], *, system: str | None = None) -> str:
        resp = self._client.chat(
            model=self.settings.ollama_model,
            messages=self._messages(messages, system),
            options={"temperature": 0.3},
        )
        return resp["message"]["content"]

    def stream_chat(self, messages: list[dict], *, system: str | None = None) -> Iterator[str]:
        stream = self._client.chat(
            model=self.settings.ollama_model,
            messages=self._messages(messages, system),
            stream=True,
            options={"temperature": 0.3},
        )
        for chunk in stream:
            content = (chunk.get("message") or {}).get("content")
            if content:
                yield content
