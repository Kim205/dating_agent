"""Tóm tắt tình hình và đánh giá mức độ tương hợp với từng đối tượng."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from .drafter import render_transcript
from .llm import LLM
from .profile import Profile
from .store import Store


class Stage(str, Enum):
    opening = "opening"                  # mới match / mới chào
    getting_to_know = "getting_to_know"  # đang tìm hiểu cơ bản
    deepening = "deepening"              # nói chuyện sâu hơn, có kết nối
    ready_to_meet = "ready_to_meet"      # đủ tín hiệu để cân nhắc gặp
    stalled = "stalled"                  # chững lại / ít phản hồi
    ended = "ended"                      # một bên dừng


STAGE_VI = {
    "opening": "Mở đầu",
    "getting_to_know": "Đang tìm hiểu",
    "deepening": "Đang thân hơn",
    "ready_to_meet": "Có thể cân nhắc gặp",
    "stalled": "Chững lại",
    "ended": "Đã dừng",
}


class Fact(BaseModel):
    topic: str = Field(description="Ví dụ: công việc, nơi sống, sở thích, gia đình, mục tiêu")
    detail: str


class CriterionScore(BaseModel):
    name: str = Field(description="Tên tiêu chí, đúng như trong hồ sơ")
    score: int = Field(description="0-10")
    evidence: str = Field(description="Dẫn chứng từ cuộc trò chuyện; ghi 'chưa đủ thông tin' nếu chưa biết")
    known: bool = Field(description="false nếu chưa có đủ thông tin để chấm tiêu chí này")


class AssessmentOutput(BaseModel):
    summary: str = Field(description="Tóm tắt 3-5 câu về đối phương và diễn biến cuộc trò chuyện")
    facts: list[Fact]
    stage: Stage
    criteria: list[CriterionScore]
    green_flags: list[str]
    red_flags: list[str]
    dealbreaker_hits: list[str] = Field(description="Các dealbreaker của chủ nhân đã bị chạm, kèm dẫn chứng")
    open_questions: list[str] = Field(description="Những điều quan trọng chưa biết, nên tìm hiểu tiếp")
    next_step: str = Field(description="Gợi ý bước tiếp theo cho chủ nhân")
    suggested_level: str = Field(
        description="id của mức quan hệ nên áp dụng tiếp theo (giữ nguyên nếu chưa nên đổi); để trống nếu hồ sơ không có mức nào"
    )


def build_system_prompt(profile: Profile) -> str:
    personality = ""
    if not profile.personality.is_empty():
        personality = f"""
# Tính cách của {profile.me.name}
{profile.personality.to_prompt()}

Dùng phần này để đánh giá đối phương có hợp với cách {profile.me.name} kết nối không, ví dụ: có tôn trọng
không gian riêng, phản ứng thế nào khi {profile.me.name} chia sẻ (thấu hiểu hay phán xét), có bắt được sự
hài hước, có quan tâm tự nhiên mà không truy hỏi. Báo cáo này chỉ {profile.me.name} đọc.
"""
    levels = ""
    if profile.relationship_levels:
        levels = "\n# Các mức quan hệ (chủ nhân tự quyết khi nào chuyển mức)\n" + "\n".join(
            f"- id={lv.id}: {lv.name}. {lv.goal}" for lv in profile.relationship_levels
            if not lv.requires_owner_confirmation
        ) + "\nChỉ gợi ý lên mức khi đối phương đã thể hiện đủ tin cậy theo cách nhìn nhận quan hệ của chủ nhân.\n"
    return f"""Bạn là cố vấn hẹn hò khách quan cho {profile.me.name}. Đọc cuộc trò chuyện với một đối tượng và
đánh giá mức độ phù hợp dựa trên hồ sơ và tiêu chí của {profile.me.name}.

# Hồ sơ và tiêu chí của {profile.me.name}
{profile.to_prompt_yaml(include_voice=False)}
{personality}{levels}
# Nguyên tắc
- Chỉ dựa vào những gì có trong cuộc trò chuyện và bio. Không suy diễn quá mức.
- Chấm từng tiêu chí trong compatibility_criteria thang 0-10. Nếu chưa đủ thông tin, đặt known=false
  và score=5.
- Nêu cả điểm tốt và điểm đáng lo một cách công bằng, tôn trọng đối phương.
- Cảnh báo rõ dấu hiệu lừa đảo (xin tiền, rủ đầu tư, đòi chuyển kênh rất sớm, chuyện quá hoàn hảo).
- Viết bằng tiếng Việt, ngắn gọn.
"""


def overall_score(profile: Profile, out: AssessmentOutput) -> int:
    """Điểm tổng 0-100 tính bằng code từ điểm từng tiêu chí, có trọng số.

    Tiêu chí chưa đủ thông tin được tính một nửa trọng số để điểm không bị thổi phồng
    khi mới nói chuyện ít. Chạm dealbreaker thì giới hạn tối đa 20.
    """
    weights = {c.name: c.weight for c in profile.compatibility_criteria}
    total = weighted = 0.0
    for c in out.criteria:
        w = weights.get(c.name, 1.0) * (1.0 if c.known else 0.5)
        total += w
        weighted += w * max(0, min(10, c.score))
    score = round(weighted / total * 10) if total else 50
    if out.dealbreaker_hits:
        score = min(score, 20)
    return int(score)


def confidence(out: AssessmentOutput) -> str:
    if not out.criteria:
        return "thấp"
    ratio = sum(c.known for c in out.criteria) / len(out.criteria)
    return "cao" if ratio >= 0.8 else "trung bình" if ratio >= 0.4 else "thấp"


def assess(store: Store, llm: LLM, profile: Profile, match_name: str) -> dict:
    match = store.get_match(match_name)
    messages = store.messages(match.id)
    out = llm.parse(
        system=build_system_prompt(profile),
        user=render_transcript(profile, match, messages)
        + f"\nid mức quan hệ hiện tại: {lv.id if (lv := profile.level(match.level)) else '(không có)'}"
        + "\n\nHãy đánh giá.",
        schema=AssessmentOutput,
        effort="high",
    )
    score = overall_score(profile, out)
    restricted = {lv.id for lv in profile.relationship_levels if lv.requires_owner_confirmation}
    if out.suggested_level in restricted:  # mức chỉ chủ nhân được gán, không gợi ý
        out.suggested_level = match.level or ""
    data = out.model_dump(mode="json")
    data["confidence"] = confidence(out)
    data["message_count"] = len(messages)
    store.add_assessment(match.id, data, score)
    return {**data, "overall_score": score}


def pipeline_report(store: Store, profile: Profile) -> list[dict]:
    """Bảng tổng hợp tất cả đối tượng đang hoạt động, xếp theo điểm tương hợp."""
    rows = []
    for m in store.list_matches():
        msgs = store.messages(m.id)
        a = store.latest_assessment(m.id)
        pending = sum(1 for d in store.pending_drafts() if d.match_id == m.id)
        lv = profile.level(m.level)
        rows.append({
            "name": m.name,
            "level": lv.name if lv else "",
            "app": m.app,
            "messages": len(msgs),
            "waiting_on": "" if not msgs else ("bạn" if msgs[-1].sender == "them" else m.name),
            "pending_drafts": pending,
            "score": a["overall_score"] if a else None,
            "confidence": a["confidence"] if a else "",
            "stage": STAGE_VI.get(a["stage"], a["stage"]) if a else "Chưa đánh giá",
            "stale": bool(a) and a.get("message_count", 0) < len(msgs),
            "red_flags": (a["red_flags"] + a["dealbreaker_hits"]) if a else [],
            "next_step": a["next_step"] if a else "",
        })
    rows.sort(key=lambda r: (r["score"] is None, -(r["score"] or 0)))
    return rows
