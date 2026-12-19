"""Hồ sơ người dùng: giọng văn, hiểu biết về bản thân, tiêu chí và giới hạn."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator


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


class Warmth(BaseModel):
    """Lớp tinh tế / EQ bổ sung lên giọng văn gốc, để không khô khan nhưng cũng không máy móc."""

    principles: list[str] = Field(default_factory=list)
    avoid: list[str] = Field(default_factory=list)

    def to_prompt(self) -> str:
        parts = []
        if self.principles:
            parts.append("Nên:\n" + "\n".join(f"- {x}" for x in self.principles))
        if self.avoid:
            parts.append("Tránh:\n" + "\n".join(f"- {x}" for x in self.avoid))
        return "\n\n".join(parts)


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


class Example(BaseModel):
    them: str
    me: str = ""
    action: str = ""  # thay cho câu trả lời, vd "Chuyển cho chủ nhân tự trả lời"
    context: str = ""  # tình huống, vd "nếu người kia tiếp tục thể hiện sự mệt mỏi thực sự"


class RelationshipLevel(BaseModel):
    """Cách cư xử theo mức độ thân với từng người (người lạ, đang tìm hiểu, ...)."""

    id: str
    name: str
    # true: chỉ áp dụng khi chủ nhân tự gán; agent không bao giờ tự gợi ý mức này.
    requires_owner_confirmation: bool = False
    condition: str = ""
    goal: str = ""
    behaviors: list[str] = Field(default_factory=list)
    allowed_topics: list[str] = Field(default_factory=list)
    forbidden_topics: list[str] = Field(default_factory=list)
    when_pushed: str = ""
    limits: list[str] = Field(default_factory=list)
    caring: list[str] = Field(default_factory=list)
    when_judged: list[str] = Field(default_factory=list)
    # Mục bổ sung tuỳ ý: {"Tên mục": [ý 1, ý 2]}
    sections: dict[str, list[str]] = Field(default_factory=dict)
    examples: list[Example] = Field(default_factory=list)
    rules: list[str] = Field(default_factory=list)

    def to_prompt(self, owner: str) -> str:
        parts = [f"Mức quan hệ hiện tại: {self.name}"]
        if self.condition:
            parts.append(f"Điều kiện áp dụng: {self.condition}")
        if self.goal:
            parts.append(f"Mục tiêu: {self.goal}")
        for title, items in [("Hành vi", self.behaviors), ("Chủ đề có thể nói", self.allowed_topics),
                             ("Chủ đề KHÔNG được nói", self.forbidden_topics),
                             ("Những giới hạn vẫn tồn tại", self.limits),
                             ("Cách quan tâm người khác", self.caring), ("Khi bị đánh giá", self.when_judged),
                             *self.sections.items(), ("Luật", self.rules)]:
            if items:
                parts.append(f"{title}:\n" + "\n".join(f"- {x}" for x in items))
        if self.when_pushed:
            parts.append(f"Khi bị hỏi quá sâu: {self.when_pushed}")
        if self.examples:
            parts.append("Ví dụ (học tinh thần, không chép nguyên văn):\n" + "\n".join(
                (f"- ({e.context})\n  " if e.context else "- ") + f"Đối phương: {e.them}\n  "
                + (f"{owner}: {e.me}" if e.me else f"Hành động: {e.action}")
                for e in self.examples))
        return "\n\n".join(parts)


class BehaviorRule(BaseModel):
    situation: str
    response: str


class PrivacySection(BaseModel):
    title: str
    items: list[str] = Field(default_factory=list)
    note: str = ""


class Privacy(BaseModel):
    """Quy tắc bảo mật: ưu tiên cao hơn mọi quy tắc tính cách, phong cách, mức quan hệ."""

    sections: list[PrivacySection] = Field(default_factory=list)

    def to_prompt(self) -> str:
        out = []
        for i, sec in enumerate(self.sections, 1):
            body = "\n".join(f"- {x}" for x in sec.items)
            out.append(f"{i}. {sec.title}\n{body}" + (f"\n{sec.note}" if sec.note else ""))
        return "\n\n".join(out)


# Quyền dùng một loại thông tin ở một mức quan hệ.
PERMISSIONS = {
    "allow": "Có: dùng thoải mái",
    "limited": "Hạn chế: chỉ nhắc nhẹ, ngắn, khi phù hợp",
    "selective": "Chọn lọc: chỉ phần đã thành quan điểm chính thức của chủ nhân",
    "approve": "Duyệt: chủ nhân phải trực tiếp xác nhận nội dung trước khi gửi",
    "deny": "Không: tuyệt đối không dùng",
}
_ALIASES = {"có": "allow", "co": "allow", "hạn chế": "limited", "han che": "limited", "chọn lọc": "selective",
            "chon loc": "selective", "duyệt": "approve", "duyet": "approve", "không": "deny", "khong": "deny"}


class InfoPermission(BaseModel):
    """Một dòng trong bảng phân loại quyền sử dụng thông tin."""

    topic: str
    levels: dict[str, str] = Field(default_factory=dict)  # level id -> allow/limited/selective/approve/deny

    @field_validator("levels")
    @classmethod
    def _normalize(cls, v: dict[str, str]) -> dict[str, str]:
        out = {}
        for k, val in v.items():
            key = _ALIASES.get(str(val).strip().lower(), str(val).strip().lower())
            if key not in PERMISSIONS:
                raise ValueError(f"Quyền '{val}' không hợp lệ, dùng: {', '.join(PERMISSIONS)} hoặc Có/Hạn chế/Chọn lọc/Duyệt/Không")
            out[k] = key
        return out

    def for_level(self, level_id: str | None) -> str:
        # Không khai báo cho mức này thì coi như phải duyệt (an toàn).
        return self.levels.get(level_id or "", "approve")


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
    warmth: Warmth = Field(default_factory=Warmth)
    personality: Personality = Field(default_factory=Personality)
    relationship_levels: list[RelationshipLevel] = Field(default_factory=list)
    privacy: Privacy = Field(default_factory=Privacy)
    # Hướng dẫn hành vi: tình huống -> phản ứng mang phong cách chủ nhân (áp dụng cho mọi mức).
    behavior_guide: list[BehaviorRule] = Field(default_factory=list)
    info_permissions: list[InfoPermission] = Field(default_factory=list)
    boundaries: Boundaries = Field(default_factory=Boundaries)

    @classmethod
    def load(cls, path: str | Path) -> "Profile":
        with open(path, encoding="utf-8") as f:
            return cls.model_validate(yaml.safe_load(f))

    def level(self, level_id: str | None) -> RelationshipLevel | None:
        """Mức quan hệ theo id; không có thì lấy mức đầu tiên (thường là người lạ)."""
        for lv in self.relationship_levels:
            if lv.id == level_id:
                return lv
        return self.relationship_levels[0] if self.relationship_levels else None

    def permissions_prompt(self, level_id: str | None) -> str:
        if not self.info_permissions:
            return ""
        groups: dict[str, list[str]] = {}
        for row in self.info_permissions:
            groups.setdefault(row.for_level(level_id), []).append(row.topic)
        return "\n".join(f"- [{PERMISSIONS[k]}] {'; '.join(groups[k])}" for k in PERMISSIONS if k in groups)

    def permission(self, topic: str, level_id: str | None) -> str | None:
        for row in self.info_permissions:
            if row.topic.strip().lower() == topic.strip().lower():
                return row.for_level(level_id)
        return None

    def to_prompt_yaml(self, *, include_voice: bool = True) -> str:
        # Tính cách được đưa vào prompt riêng, kèm quy tắc không tiết lộ.
        exclude = {"warmth", "personality", "relationship_levels", "privacy", "info_permissions", "behavior_guide"} | (set() if include_voice else {"voice"})
        data = self.model_dump(exclude=exclude)
        return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
