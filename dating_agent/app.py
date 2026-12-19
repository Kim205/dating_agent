"""Khởi tạo chung cho CLI và web: đường dẫn dữ liệu, hồ sơ, store, LLM."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from .llm import LLM, ClaudeLLM
from .profile import Profile
from .store import Store

DATA_DIR = Path(os.environ.get("DATING_AGENT_DATA", "data"))


@dataclass
class App:
    profile: Profile
    store: Store
    _llm: LLM | None = None

    @property
    def llm(self) -> LLM:
        if self._llm is None:
            self._llm = ClaudeLLM()
        return self._llm


def load_app(data_dir: Path = DATA_DIR, llm: LLM | None = None) -> App:
    profile_path = data_dir / "profile.yaml"
    if not profile_path.exists():
        raise SystemExit(
            f"Chưa có {profile_path}. Chạy `dating-agent init` rồi sửa file đó theo thông tin của bạn."
        )
    return App(Profile.load(profile_path), Store(data_dir / "dating.db"), llm)


ME_PREFIX = re.compile(r"^\s*(me|tôi|toi|mình|minh|you|bạn đã gửi)\s*:\s*", re.I)
THEM_PREFIX = re.compile(r"^\s*([^:]{1,30})\s*:\s*")


def parse_pasted(text: str, my_name: str) -> list[tuple[str, str]]:
    """Đọc đoạn hội thoại dán từ app. Mỗi dòng dạng 'Tên: nội dung'.

    Dòng bắt đầu bằng 'Me:' / 'Tôi:' / tên của bạn là tin của bạn; tên khác là của đối phương.
    Dòng không có tiền tố được nối vào tin ngay trước đó.
    """
    mine = re.compile(rf"^\s*{re.escape(my_name)}\s*:\s*", re.I)
    out: list[tuple[str, str]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        if (m := ME_PREFIX.match(line)) or (m := mine.match(line)):
            out.append(("me", line[m.end():].strip()))
        elif m := THEM_PREFIX.match(line):
            out.append(("them", line[m.end():].strip()))
        elif out:
            out[-1] = (out[-1][0], out[-1][1] + "\n" + line.strip())
        else:
            out.append(("them", line.strip()))
    return out
