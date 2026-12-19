"""Chế độ giả lập: chủ nhân đóng vai người đối diện, agent trả lời như chủ nhân.

Mỗi lượt agent soạn nháp như bình thường rồi tự "gửi" phương án đầu, kèm các phương án khác và cảnh báo
để chủ nhân thấy ngoài đời agent sẽ dừng lại ở đâu. Chủ nhân có thể sửa câu trả lời; bản sửa được lưu
như mọi lần sửa nháp khác, nên agent học giọng văn từ đó.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import drafter
from .llm import LLM
from .profile import Profile
from .store import Store


@dataclass
class SimTurn:
    draft_id: int
    reply: str
    alternatives: list[str]
    rationale: str
    flags: list[str] = field(default_factory=list)
    would_pause: bool = False  # ngoài đời agent sẽ dừng lại chờ chủ nhân quyết


def start(store: Store, profile: Profile, name: str, level: str | None = None, bio: str = "") -> None:
    """Tạo (hoặc làm mới) một cuộc giả lập với nhân vật `name`."""
    try:
        m = store.get_match(name)
        if not m.sandbox:
            raise ValueError(f"'{name}' là cuộc trò chuyện thật, hãy đặt tên khác cho giả lập")
        store.clear_conversation(m.id)
    except KeyError:
        store.add_match(name, "giả lập", bio, sandbox=True)
    if level:
        if level not in {lv.id for lv in profile.relationship_levels}:
            raise ValueError(f"Không có mức '{level}'")
        store.set_match_level(name, level)


def turn(store: Store, llm: LLM, profile: Profile, name: str, text: str | None = None, hint: str = "") -> SimTurn:
    """Một lượt: nếu có `text` thì đó là tin của nhân vật; không có thì agent tự mở lời / nhắn tiếp."""
    m = store.get_match(name)
    if not m.sandbox:
        raise ValueError(f"'{name}' không phải cuộc giả lập")
    if text and text.strip():
        store.add_message(m.id, "them", text)
    res = drafter.draft_reply(store, llm, profile, name, hint)
    draft = store.get_draft(res.draft_id)
    reply = drafter.approve(store, res.draft_id, 1)
    return SimTurn(res.draft_id, reply, res.output.variants[1:], res.output.rationale, res.flags, draft.needs_human)


def correct(store: Store, draft_id: int, text: str) -> None:
    """Sửa câu trả lời agent vừa gửi trong giả lập. Agent học từ bản sửa."""
    draft = store.get_draft(draft_id)
    m = next((x for x in store.list_matches(sandbox=True, include_closed=True) if x.id == draft.match_id), None)
    if m is None:
        raise ValueError("Bản nháp này không thuộc cuộc giả lập")
    if draft.status not in ("approved", "edited") or not draft.final_text:
        raise ValueError("Chỉ sửa được câu trả lời đã gửi")
    store.update_last_message(m.id, "me", draft.final_text, text)
    store.resolve_draft(draft_id, "edited", text.strip())
