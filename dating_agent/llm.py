"""Lớp gọi Claude. Tách riêng để test có thể thay bằng client giả."""

from __future__ import annotations

import os
from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

DEFAULT_MODEL = os.environ.get("DATING_AGENT_MODEL", "claude-opus-5-5")


class LLM(Protocol):
    def parse(self, *, system: str | list[str], user: str, schema: type[T], effort: str = "medium") -> T: ...


class RefusedError(RuntimeError):
    pass


class ClaudeLLM:
    """Gọi Claude với structured output (Pydantic) và fallback phía server khi bị từ chối."""

    def __init__(self, model: str = DEFAULT_MODEL, client=None):
        import anthropic

        self.model = model
        self.client = client or anthropic.Anthropic()

    def parse(self, *, system: str | list[str], user: str, schema: type[T], effort: str = "medium") -> T:
        parts = [system] if isinstance(system, str) else [x for x in system if x]
        # Phần đầu (hồ sơ) ổn định giữa các lần gọi nên được cache; phần sau (vd mức quan hệ
        # của từng người) thay đổi theo đối tượng nên để sau điểm cache.
        blocks = [{"type": "text", "text": parts[0], "cache_control": {"type": "ephemeral"}}]
        blocks += [{"type": "text", "text": x} for x in parts[1:]]
        response = self.client.beta.messages.parse(
            model=self.model,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            thinking={"type": "adaptive"},
            output_config={"effort": effort},
            system=blocks,
            messages=[{"role": "user", "content": user}],
            output_format=schema,
        )
        if response.stop_reason == "refusal":
            raise RefusedError("Claude từ chối yêu cầu này. Bạn hãy tự xử lý cuộc trò chuyện.")
        if response.parsed_output is None:
            raise RuntimeError(f"Không đọc được kết quả (stop_reason={response.stop_reason})")
        return response.parsed_output
