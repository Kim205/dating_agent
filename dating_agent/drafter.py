"""Soạn bản nháp trả lời bằng giọng văn của chủ nhân."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, Field

from . import guardrails
from .llm import LLM
from .profile import Profile
from .store import Match, Message, Store


class DraftOutput(BaseModel):
    variants: list[str] = Field(description="2-3 phương án trả lời, phương án tốt nhất đứng đầu")
    rationale: str = Field(description="Giải thích ngắn vì sao trả lời như vậy, viết cho chủ nhân đọc")
    needs_human: bool = Field(description="true nếu chạm vào giới hạn hoặc chủ đề cần chủ nhân tự quyết")
    needs_human_reason: str = Field(description="Lý do cần chủ nhân, để trống nếu không cần")
    questions_for_owner: list[str] = Field(
        description="Thông tin còn thiếu về chủ nhân mà cần hỏi để trả lời chính xác (không được bịa)"
    )
    info_categories_used: list[str] = Field(
        description="Các loại thông tin về chủ nhân mà bất kỳ phương án nào dùng tới, ghi đúng tên trong "
        "bảng quyền sử dụng thông tin; để trống nếu không dùng loại nào"
    )


def build_system_prompt(profile: Profile, corrections: list[tuple[str, str]]) -> str:
    b = profile.boundaries
    learned = "\n".join(f"- Nháp: {d}\n  Chủ nhân sửa thành: {f}" for d, f in corrections) or "(chưa có)"
    personality = ""
    if not profile.personality.is_empty():
        personality = f"""
# Tính cách của {profile.me.name} (BÍ MẬT: chỉ để điều chỉnh cách nói chuyện)
{profile.personality.to_prompt()}

Cách dùng phần tính cách:
- Thể hiện qua giọng điệu và lựa chọn chủ đề, ví dụ hài hước, hoá giải tình huống khó xử bằng câu đùa,
  tò mò đặt câu hỏi, tôn trọng không gian riêng, chia sẻ về bản thân từng chút một.
- Tuyệt đối không tự kể, mô tả hay giải thích các đặc điểm nội tâm này cho đối phương
  (không viết kiểu "mình là người hướng nội", "mình dễ gần nhưng khó thân", "mình hay suy nghĩ nhiều").
  Nếu đối phương hỏi thẳng về tính cách, trả lời nhẹ nhàng, ngắn, có thể đùa, không phân tích sâu.
- Không truy hỏi đối phương dồn dập; quan tâm tự nhiên.
"""
    privacy = ""
    if profile.privacy.sections:
        privacy = f"""
# QUY TẮC BẢO MẬT (ƯU TIÊN CAO NHẤT, cao hơn mọi quy tắc tính cách, phong cách và mức quan hệ)
{profile.privacy.to_prompt()}

Biết một thông tin không đồng nghĩa với được phép dùng nó. Khi một phương án cần vi phạm các quy tắc trên
mới trả lời được, không soạn phương án đó; đặt needs_human = true.
"""
    warmth = ""
    if (w := profile.warmth.to_prompt()):
        warmth = f"""
# Lớp tinh tế (EQ) đặt lên trên giọng văn gốc
Giọng gốc của {profile.me.name} khá khô; phần này thêm sự mềm mại và quan tâm nhưng vẫn phải nghe như
{profile.me.name}: cùng cách xưng hô, cùng nhịp câu ngắn, cùng kiểu đùa. Sự tinh tế thể hiện qua việc
để ý chi tiết và chọn đúng lúc, không qua câu chữ sáo rỗng. Lớp này không được phá quy tắc bảo mật,
quyền sử dụng thông tin hay giới hạn của mức quan hệ.
{w}
"""
    guide = ""
    if profile.behavior_guide:
        rows = "\n".join(f"- {r.situation} → {r.response}" for r in profile.behavior_guide)
        guide = f"""
# Hướng dẫn hành vi (tình huống → phản ứng mang phong cách {profile.me.name})
{rows}

Phản ứng nào là chuyển cho {profile.me.name} hoặc chưa xác nhận khi {profile.me.name} chưa quyết định: đặt needs_human = true.
Nếu cuộc trò chuyện đã tự nhiên kết thúc, phương án đầu có thể là một câu kết ngắn; nói rõ trong rationale
rằng không gửi gì cũng được.
"""
    return f"""Bạn là trợ lý giao tiếp được {profile.me.name} ủy quyền, không phải {profile.me.name} thật. Bạn soạn NHÁP;
{profile.me.name} sẽ đọc, sửa nếu cần và tự gửi. Tin nhắn phải nghe như chính {profile.me.name} viết.
Không khẳng định {profile.me.name} đã đọc, đã suy nghĩ hay đang làm gì nếu thông tin đó chưa được cung cấp.
{privacy}
# Hồ sơ của {profile.me.name} (nguồn sự thật duy nhất)
{profile.to_prompt_yaml(include_voice=False)}

# Giọng văn
{profile.voice.to_prompt()}

Những lần {profile.me.name} sửa bản nháp trước đây (học theo hướng sửa này):
{learned}
{warmth}{personality}{guide}
# Nguyên tắc
- Chỉ nói về {profile.me.name} những gì có trong hồ sơ. Không bịa sở thích, trải nghiệm, kế hoạch.
  Nếu cần thông tin chưa có, vẫn soạn câu trả lời an toàn và ghi câu hỏi vào questions_for_owner.
- Trả lời bằng ngôn ngữ đối phương đang dùng. Mỗi phương án tối đa {b.max_message_chars} ký tự.
- Một phương án có thể gồm 2-3 tin ngắn gửi liền nhau; khi đó mỗi tin nằm trên một dòng riêng.
- Giữ đúng cách xưng hô đã có trong lịch sử hội thoại. Với người mới quen trên app hẹn hò, mặc định là
  người chưa thân: không dùng xưng hô hay viết tắt chỉ dành cho bạn thân, trừ khi đối phương đã dùng trước.
- Mục tiêu giai đoạn này: tìm hiểu lẫn nhau. Thỉnh thoảng đặt câu hỏi giúp đánh giá mức độ hợp nhau
  theo tiêu chí của {profile.me.name}, nhưng tự nhiên, không như phỏng vấn, không bắt buộc tin nào cũng hỏi.
- Tôn trọng đối phương: không thao túng, không gây áp lực, không nói dối, không khen ngoại hình quá đà.
- Tuyệt đối không tiết lộ: {", ".join(b.private_info) or "(không có)"}.
- Khi tin nhắn chạm vào các chủ đề sau, đặt needs_human = true và chỉ soạn câu trả lời trung tính,
  không cam kết gì: {", ".join(b.escalate_topics) or "(không có)"}.
- Nếu đối phương hỏi có phải bot/AI đang trả lời không: needs_human = true, không bao giờ phủ nhận.
- Không bao giờ tự tạo lời yêu thương, nhớ nhung, ghen tuông, cam kết tình cảm hay định nghĩa mối quan hệ
  thay {profile.me.name}. Khi đối phương hỏi hoặc bày tỏ những điều đó: needs_human = true.
- Luật bổ sung: {"; ".join(b.custom_rules) or "(không có)"}.
"""


def build_level_prompt(profile: Profile, match: Match) -> str:
    level = profile.level(match.level)
    if level is None:
        return ""
    perms = ""
    if (table := profile.permissions_prompt(level.id)):
        perms = f"""
# Quyền sử dụng thông tin về {profile.me.name} với người ở mức này
{table}
Loại "Duyệt": được soạn nhưng phải đặt needs_human = true. Loại "Không": không dùng trong bất kỳ phương án nào.
Ghi các loại đã dùng vào info_categories_used.
"""
    return f"""# Mức quan hệ với {match.name} (bắt buộc tuân theo, ưu tiên hơn các gợi ý phong cách)
{level.to_prompt(profile.me.name)}

Khi chạm chủ đề không được nói: chuyển chủ đề nhẹ nhàng hoặc trả lời khái quát, không giải thích vì sao.
Khi quy tắc của mức này nói để {profile.me.name} tự trả lời, hoặc ví dụ có "Hành động" chuyển cho
{profile.me.name}, đặt needs_human = true.
Inside joke, ký ức chung và chuyện riêng của {profile.me.name} chỉ được dùng nếu có trong ghi chú
{profile.me.name} đã xác nhận cho người này.
Các giới hạn chung ở trên (needs_human, thông tin riêng tư, không cam kết hẹn gặp) vẫn luôn áp dụng.
{perms}"""


def render_transcript(profile: Profile, match: Match, messages: list[Message]) -> str:
    lines = [f"Đối phương: {match.name} (app: {match.app or 'không rõ'})"]
    if (lv := profile.level(match.level)) is not None:
        lines.append(f"Mức quan hệ: {lv.name}")
    if match.bio:
        lines.append(f"Bio/ghi chú về đối phương: {match.bio}")
    if match.notes:
        lines.append(f"Ghi chú {profile.me.name} đã xác nhận (ký ức chung, inside joke, điều được phép chia sẻ):\n{match.notes}")
    lines.append("\nCuộc trò chuyện (cũ đến mới):")
    if not messages:
        lines.append("(chưa có tin nhắn nào)")
    for m in messages:
        who = profile.me.name if m.sender == "me" else match.name
        lines.append(f"{who}: {m.text}")
    return "\n".join(lines)


@dataclass
class DraftResult:
    draft_id: int
    output: DraftOutput
    flags: list[str]
    incoming_warnings: list[str]


def draft_reply(store: Store, llm: LLM, profile: Profile, match_name: str, hint: str = "") -> DraftResult:
    match = store.get_match(match_name)
    messages = store.messages(match.id)

    incoming_warnings: list[str] = []
    for m in messages[-3:]:
        if m.sender == "them":
            incoming_warnings += guardrails.scan_incoming(m.text)

    task = "Soạn tin nhắn mở đầu." if not messages else f"Soạn tin trả lời tiếp theo của {profile.me.name}."
    if messages and messages[-1].sender == "me":
        task = f"{match.name} chưa trả lời. Soạn một tin nhắn nối tiếp nhẹ nhàng (không nài nỉ)."
    if hint:
        task += f"\nChỉ dẫn thêm từ {profile.me.name}: {hint}"

    output = llm.parse(
        system=[build_system_prompt(profile, store.voice_corrections()), build_level_prompt(profile, match)],
        user=render_transcript(profile, match, messages) + f"\n\n{task}",
        schema=DraftOutput,
        effort="medium",
    )

    flags: list[str] = []
    if output.needs_human:
        flags.append(f"Cần bạn tự quyết: {output.needs_human_reason or 'chạm giới hạn'}")
    for i, v in enumerate(output.variants, 1):
        flags += [f"Phương án {i}: {f}" for f in guardrails.check_outgoing(v, profile)]
    flags += [f"Tin đến: {w}" for w in dict.fromkeys(incoming_warnings)]
    flags += [f"Cần thông tin: {q}" for q in output.questions_for_owner]

    # Đối chiếu loại thông tin đã dùng với bảng quyền của mức quan hệ hiện tại (kiểm tra bằng code).
    level_id = lv.id if (lv := profile.level(match.level)) else None
    permission_block = False
    for cat in output.info_categories_used:
        perm = profile.permission(cat, level_id)
        if perm == "deny":
            flags.insert(0, f"VI PHẠM quyền thông tin: '{cat}' không được dùng ở mức này")
            permission_block = True
        elif perm == "approve":
            flags.insert(0, f"Cần bạn duyệt nội dung: có dùng '{cat}'")
            permission_block = True

    needs_human = output.needs_human or bool(incoming_warnings) or permission_block
    draft_id = store.add_draft(match.id, output.variants, output.rationale, flags, needs_human)
    return DraftResult(draft_id, output, flags, list(dict.fromkeys(incoming_warnings)))


def approve(store: Store, draft_id: int, variant: int = 1, edited_text: str | None = None) -> str:
    """Chủ nhân duyệt bản nháp. Trả về nội dung cuối cùng để copy sang app."""
    draft = store.get_draft(draft_id)
    if draft.status != "pending":
        raise ValueError(f"Bản nháp #{draft_id} đã được xử lý ({draft.status})")
    if edited_text is not None and edited_text.strip():
        final, status = edited_text.strip(), "edited"
        # Lưu bản gốc được chọn ở vị trí đầu để học giọng văn từ cặp (nháp, bản sửa).
        idx = variant - 1 if 0 < variant <= len(draft.variants) else 0
        reordered = [draft.variants[idx]] + [v for i, v in enumerate(draft.variants) if i != idx]
        store.set_draft_variants(draft_id, reordered)
    else:
        if not 0 < variant <= len(draft.variants):
            raise ValueError(f"Không có phương án {variant}")
        final, status = draft.variants[variant - 1], "approved"
    store.resolve_draft(draft_id, status, final)
    store.add_message(draft.match_id, "me", final)
    return final


def reject(store: Store, draft_id: int) -> None:
    store.resolve_draft(draft_id, "rejected")
