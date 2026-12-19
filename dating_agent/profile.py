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
    samples: list[str] = Field(default_factory=list)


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
    boundaries: Boundaries = Field(default_factory=Boundaries)

    @classmethod
    def load(cls, path: str | Path) -> "Profile":
        with open(path, encoding="utf-8") as f:
            return cls.model_validate(yaml.safe_load(f))

    def to_prompt_yaml(self, *, include_voice: bool = True) -> str:
        data = self.model_dump(exclude={"voice"} if not include_voice else set())
        return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
