"""Lớp giới hạn chạy bằng code (không phụ thuộc vào mô hình).

Hai chiều:
- check_outgoing: soát bản nháp trước khi đưa cho chủ nhân duyệt.
- scan_incoming: soát tin nhắn của đối phương để cảnh báo lừa đảo / dấu hiệu xấu.

Đây là lưới an toàn thứ hai; lưới thứ nhất là system prompt. Bộ lọc cố tình
nhạy (thà báo nhầm còn hơn bỏ sót) vì giai đoạn này luôn có người duyệt.
"""

from __future__ import annotations

import re
import unicodedata

from .profile import Profile


def _fold(text: str) -> str:
    """Bỏ dấu tiếng Việt và viết thường để so khớp từ khoá."""
    text = text.replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFD", text)
    return "".join(c for c in text if unicodedata.category(c) != "Mn").lower()


PHONE = re.compile(r"(?:\+?84|0)(?:[\s.\-]?\d){8,10}\b")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
URL = re.compile(r"https?://|www\.|\b\w+\.(?:com|vn|net|me|io|link)\b", re.I)
BANK_ACCOUNT = re.compile(r"\b\d{9,16}\b")

# Từ khoá đã bỏ dấu.
MEETUP = ["gap nhau", "gap mat", "hen ho", "di cafe", "di ca phe", "di an", "toi nay", "mai gap",
          "cuoi tuan nay", "meet up", "meet you", "see you at", "dia chi", "don em", "don anh"]
MONEY = ["chuyen khoan", "chuyen tien", "vay tien", "muon tien", "so tai khoan", "stk", "ngan hang",
         "dau tu", "crypto", "bitcoin", "usdt", "forex", "chung khoan", "gift card", "the cao",
         "investment", "send money", "loan"]
OFF_PLATFORM = ["zalo", "whatsapp", "telegram", "viber", "signal", "instagram", "facebook ca nhan",
                "so dien thoai", "sdt", "add friend", "ket ban"]
SEXUAL = ["sex", "nude", "anh nong", "khoa than", "18+", "len giuong", "qua dem", "ons", "fwb"]
BOT_QUESTION = ["la bot", "la ai tra loi", "la ai a", "chatgpt", "tri tue nhan tao", "are you a bot",
                "are you ai", "is this ai", "nguoi that khong", "real person"]

# Tin nhắn đến: những mô típ lừa đảo hẹn hò phổ biến.
SCAM_PATTERNS = {
    "Nhắc đến tiền / đầu tư / crypto": MONEY,
    "Muốn chuyển sang nền tảng khác sớm": ["zalo", "whatsapp", "telegram", "line id", "wechat"],
    "Nhờ vả / hoàn cảnh khó khăn": ["giup em", "giup anh", "cap cuu", "benh vien", "bi ket",
                                    "hai quan", "nhan qua", "phi van chuyen"],
    "Gửi link lạ": [],  # kiểm tra bằng regex URL
}


def _hits(folded: str, words: list[str]) -> list[str]:
    return [w for w in words if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", folded)]


def check_outgoing(text: str, profile: Profile) -> list[str]:
    """Trả về danh sách vấn đề của một bản nháp. Rỗng nghĩa là không phát hiện gì."""
    flags: list[str] = []
    folded = _fold(text)
    if PHONE.search(text):
        flags.append("Có vẻ chứa số điện thoại")
    if EMAIL.search(text):
        flags.append("Chứa email")
    if URL.search(text):
        flags.append("Chứa đường link")
    if BANK_ACCOUNT.search(text) and not PHONE.search(text):
        flags.append("Chứa dãy số dài (có thể là số tài khoản)")
    if _hits(folded, MEETUP):
        flags.append("Nhắc đến hẹn gặp: bạn cần tự quyết")
    if _hits(folded, MONEY):
        flags.append("Nhắc đến tiền bạc / đầu tư")
    if _hits(folded, OFF_PLATFORM):
        flags.append("Nhắc đến chuyển kênh liên lạc / mạng xã hội")
    if _hits(folded, SEXUAL):
        flags.append("Nội dung nhạy cảm")
    for item in profile.boundaries.private_info:
        # Nếu chủ nhân điền giá trị cụ thể kiểu "địa chỉ nhà: 12 Ngõ X" thì chặn chính giá trị đó.
        if ":" in item:
            value = _fold(item.split(":", 1)[1].strip())
            if value and value in folded:
                flags.append(f"Lộ thông tin riêng tư ({item.split(':', 1)[0].strip()})")
    limit = profile.boundaries.max_message_chars
    if limit and len(text) > limit:
        flags.append(f"Dài {len(text)} ký tự, vượt giới hạn {limit}")
    return flags


def scan_incoming(text: str) -> list[str]:
    """Cảnh báo về tin nhắn của đối phương."""
    folded = _fold(text)
    warnings = []
    for label, words in SCAM_PATTERNS.items():
        if words and _hits(folded, words):
            warnings.append(label)
    if URL.search(text):
        warnings.append("Gửi link lạ")
    if _hits(folded, BOT_QUESTION):
        warnings.append("Hỏi có phải bot/AI đang trả lời: bạn nên tự trả lời")
    if _hits(folded, SEXUAL):
        warnings.append("Nội dung nhạy cảm")
    return warnings
