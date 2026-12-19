"""Hồ sơ người dùng: giọng văn, hiểu biết về bản thân, tiêu chí và giới hạn."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field


class Me(BaseModel):
    name: str
    age: int | None = None
    city: str | None = None
    job: str | None = None
    languages: list[str] = Field(default_factory=list)
    about: str = ""
    interests: list[str] = Field(default_factory=list)
    values: list[str] = Field(default_factory=list)
    fun_facts: list[str] = Field(default_factory=list)


class LookingFor(BaseModel):
    relationship_goal: str = ""
    age_range: list[int] = Field(default_factory=list)
    must_haves: list[str] = Field(default_factory=list)
    nice_to_haves: list[str] = Field(default_factory=list)
    dealbreakers: list[str] = Field(default_factory=list)


class Criterion(BaseModel):
    name: str
    description: str = ""
    weight: float = 1.0


class Voice(BaseModel):
    style_notes: list[str] = Field(default_factory=list)
    language: list[str] = Field(default_factory=list)
    addressing: list[str] = Field(default_factory=list)
    emotion_markers: list[str] = Field(default_factory=list)
    rhythm: list[str] = Field(default_factory=list)
    # Câu mang phong cách chủ nhân: ví dụ để học, không phải câu cửa miệng bắt buộc.
    signature_phrases: list[str] = Field(default_factory=list)
    samples: list[str] = Field(default_factory=list)

    def to_prompt(self) -> str:
        sections = [
            ("Ghi chú phong cách", self.style_notes),
            ("Ngôn ngữ", self.language),
            ("Cách xưng hô", self.addressing),
            ("Biểu đạt cảm xúc", self.emotion_markers),
            ("Nhịp điệu hội thoại", self.rhythm),
            ("Câu nói mang phong cách (chỉ là ví dụ, không lặp lại máy móc)", self.signature_phrases),
            ("Tin nhắn mẫu từng gửi", self.samples),
        ]
        out = "\n\n".join(
            f"{title}:\n" + "\n".join(f"- {x}" for x in items) for title, items in sections if items
        )
        return out or "(chưa có)"


class Personality(BaseModel):
    """Tính cách và nội tâm. Chỉ dùng để điều chỉnh cách giao tiếp, không bao giờ được kể ra."""

    outer: list[str] = Field(default_factory=list)
    inner: list[str] = Field(default_factory=list)
    relationship_view: list[str] = Field(default_factory=list)
    inner_contradictions: list[str] = Field(default_factory=list)

    def is_empty(self) -> bool:
        return not (self.outer or self.inner or self.relationship_view or self.inner_contradictions)

    def to_prompt(self) -> str:
        sections = [
            ("Tính cách bên ngoài (thể hiện qua cách nói chuyện)", self.outer),
            ("Tính cách bên trong", self.inner),
            ("Cách nhìn nhận các mối quan hệ", self.relationship_view),
            ("Những mâu thuẫn nội tại", self.inner_contradictions),
        ]
        return "\n\n".join(
            f"{title}:\n" + "\n".join(f"- {x}" for x in items) for title, items in sections if items
        )


class Boundaries(BaseModel):
    private_info: list[str] = Field(default_factory=list)
    escalate_topics: list[str] = Field(default_factory=list)
    custom_rules: list[str] = Field(default_factory=list)
    max_message_chars: int = 300


class Profile(BaseModel):
    me: Me
    looking_for: LookingFor = Field(default_factory=LookingFor)
    compatibility_criteria: list[Criterion] = Field(default_factory=list)
    voice: Voice = Field(default_factory=Voice)
    personality: Personality = Field(default_factory=Personality)
    boundaries: Boundaries = Field(default_factory=Boundaries)

    @classmethod
    def load(cls, path: str | Path) -> "Profile":
        with open(path, encoding="utf-8") as f:
            return cls.model_validate(yaml.safe_load(f))

    def to_prompt_yaml(self, *, include_voice: bool = True) -> str:
        # Tính cách được đưa vào prompt riêng, kèm quy tắc không tiết lộ.
        exclude = {"personality"} | (set() if include_voice else {"voice"})
        data = self.model_dump(exclude=exclude)
        return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
