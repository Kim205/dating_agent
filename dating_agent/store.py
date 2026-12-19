"""Lưu trữ SQLite: đối tượng (match), tin nhắn, bản nháp, đánh giá."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS matches (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    app TEXT NOT NULL DEFAULT '',
    bio TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    level TEXT,
    notes TEXT NOT NULL DEFAULT '',
    sandbox INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    match_id INTEGER NOT NULL REFERENCES matches(id),
    sender TEXT NOT NULL CHECK (sender IN ('me', 'them')),
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY,
    match_id INTEGER NOT NULL REFERENCES matches(id),
    variants TEXT NOT NULL,
    rationale TEXT NOT NULL DEFAULT '',
    flags TEXT NOT NULL DEFAULT '[]',
    needs_human INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending',
    final_text TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assessments (
    id INTEGER PRIMARY KEY,
    match_id INTEGER NOT NULL REFERENCES matches(id),
    data TEXT NOT NULL,
    overall_score INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Match:
    id: int
    name: str
    app: str
    bio: str
    status: str
    level: str | None = None
    # Ghi chú do chủ nhân xác nhận: ký ức chung, inside joke, điều được phép chia sẻ với người này.
    notes: str = ""
    sandbox: bool = False  # cuộc trò chuyện giả lập để thử agent


@dataclass
class Message:
    id: int
    sender: str
    text: str
    created_at: str


@dataclass
class Draft:
    id: int
    match_id: int
    variants: list[str]
    rationale: str
    flags: list[str]
    needs_human: bool
    status: str
    final_text: str | None
    created_at: str


class Store:
    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        cols = {r["name"] for r in self.db.execute("PRAGMA table_info(matches)")}
        # DB tạo từ bản cũ: thêm cột còn thiếu.
        for col, ddl in [("level", "level TEXT"), ("notes", "notes TEXT NOT NULL DEFAULT ''"),
                         ("sandbox", "sandbox INTEGER NOT NULL DEFAULT 0")]:
            if col not in cols:
                self.db.execute(f"ALTER TABLE matches ADD COLUMN {ddl}")
        self.db.commit()

    # ---- matches ----
    def add_match(self, name: str, app: str = "", bio: str = "", sandbox: bool = False) -> Match:
        self.db.execute(
            "INSERT INTO matches (name, app, bio, sandbox, created_at) VALUES (?, ?, ?, ?, ?)",
            (name, app, bio, int(sandbox), _now()),
        )
        self.db.commit()
        return self.get_match(name)

    def get_match(self, name: str) -> Match:
        row = self.db.execute("SELECT * FROM matches WHERE name = ?", (name,)).fetchone()
        if row is None:
            raise KeyError(f"Không tìm thấy match '{name}'")
        return self._match(row)

    @staticmethod
    def _match(r: sqlite3.Row) -> Match:
        return Match(r["id"], r["name"], r["app"], r["bio"], r["status"], r["level"], r["notes"],
                     bool(r["sandbox"]))

    def set_match_level(self, name: str, level: str) -> None:
        self.get_match(name)
        self.db.execute("UPDATE matches SET level = ? WHERE name = ?", (level, name))
        self.db.commit()

    def set_match_notes(self, name: str, notes: str) -> None:
        self.get_match(name)
        self.db.execute("UPDATE matches SET notes = ? WHERE name = ?", (notes.strip(), name))
        self.db.commit()

    def list_matches(self, include_closed: bool = False, sandbox: bool = False) -> list[Match]:
        sql = "SELECT * FROM matches WHERE sandbox = ?"
        if not include_closed:
            sql += " AND status = 'active'"
        rows = self.db.execute(sql + " ORDER BY id", (int(sandbox),)).fetchall()
        return [self._match(r) for r in rows]

    def set_match_status(self, name: str, status: str) -> None:
        self.db.execute("UPDATE matches SET status = ? WHERE name = ?", (status, name))
        self.db.commit()

    # ---- messages ----
    def add_message(self, match_id: int, sender: str, text: str) -> None:
        self.db.execute(
            "INSERT INTO messages (match_id, sender, text, created_at) VALUES (?, ?, ?, ?)",
            (match_id, sender, text.strip(), _now()),
        )
        self.db.commit()

    def update_last_message(self, match_id: int, sender: str, old_text: str, new_text: str) -> None:
        row = self.db.execute(
            "SELECT id FROM messages WHERE match_id = ? AND sender = ? AND text = ? ORDER BY id DESC LIMIT 1",
            (match_id, sender, old_text),
        ).fetchone()
        if row:
            self.db.execute("UPDATE messages SET text = ? WHERE id = ?", (new_text.strip(), row["id"]))
            self.db.commit()

    def clear_conversation(self, match_id: int) -> None:
        self.db.execute("DELETE FROM messages WHERE match_id = ?", (match_id,))
        self.db.execute("DELETE FROM drafts WHERE match_id = ? AND status = 'pending'", (match_id,))
        self.db.commit()

    def messages(self, match_id: int) -> list[Message]:
        rows = self.db.execute(
            "SELECT * FROM messages WHERE match_id = ? ORDER BY id", (match_id,)
        ).fetchall()
        return [Message(r["id"], r["sender"], r["text"], r["created_at"]) for r in rows]

    # ---- drafts ----
    def add_draft(
        self, match_id: int, variants: list[str], rationale: str, flags: list[str], needs_human: bool
    ) -> int:
        cur = self.db.execute(
            "INSERT INTO drafts (match_id, variants, rationale, flags, needs_human, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (match_id, json.dumps(variants, ensure_ascii=False), rationale,
             json.dumps(flags, ensure_ascii=False), int(needs_human), _now()),
        )
        self.db.commit()
        return int(cur.lastrowid)

    def _draft(self, r: sqlite3.Row) -> Draft:
        return Draft(
            r["id"], r["match_id"], json.loads(r["variants"]), r["rationale"],
            json.loads(r["flags"]), bool(r["needs_human"]), r["status"], r["final_text"],
            r["created_at"],
        )

    def get_draft(self, draft_id: int) -> Draft:
        r = self.db.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,)).fetchone()
        if r is None:
            raise KeyError(f"Không tìm thấy bản nháp #{draft_id}")
        return self._draft(r)

    def pending_drafts(self) -> list[Draft]:
        rows = self.db.execute("SELECT * FROM drafts WHERE status = 'pending' ORDER BY id").fetchall()
        return [self._draft(r) for r in rows]

    def resolve_draft(self, draft_id: int, status: str, final_text: str | None = None) -> None:
        self.db.execute(
            "UPDATE drafts SET status = ?, final_text = ? WHERE id = ?", (status, final_text, draft_id)
        )
        self.db.commit()

    def set_draft_variants(self, draft_id: int, variants: list[str]) -> None:
        self.db.execute(
            "UPDATE drafts SET variants = ? WHERE id = ?",
            (json.dumps(variants, ensure_ascii=False), draft_id),
        )
        self.db.commit()

    def voice_corrections(self, limit: int = 8) -> list[tuple[str, str]]:
        """Các lần chủ nhân sửa bản nháp: (bản nháp, bản đã sửa). Dùng để học giọng văn."""
        rows = self.db.execute(
            "SELECT variants, final_text FROM drafts WHERE status = 'edited' ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [(json.loads(r["variants"])[0], r["final_text"]) for r in rows]

    # ---- assessments ----
    def add_assessment(self, match_id: int, data: dict, overall_score: int) -> None:
        self.db.execute(
            "INSERT INTO assessments (match_id, data, overall_score, created_at) VALUES (?, ?, ?, ?)",
            (match_id, json.dumps(data, ensure_ascii=False), overall_score, _now()),
        )
        self.db.commit()

    def latest_assessment(self, match_id: int) -> dict | None:
        r = self.db.execute(
            "SELECT data, overall_score, created_at FROM assessments WHERE match_id = ?"
            " ORDER BY id DESC LIMIT 1",
            (match_id,),
        ).fetchone()
        if r is None:
            return None
        return {**json.loads(r["data"]), "overall_score": r["overall_score"], "assessed_at": r["created_at"]}
