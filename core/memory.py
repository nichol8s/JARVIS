"""Local, searchable, privacy-filtered persistent personal memory for JARVIS."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import re
import sqlite3

from config.settings import ROOT
from tools.registry import Refused

DB_PATH = ROOT / "data/memory.sqlite3"
CATEGORIES = ("preference", "project", "workflow", "note")

_SECRET_RE = re.compile(
    r"(?:\b(?:password|passwd|passkey|pin code|otp|secret key|private key|seed phrase|recovery phrase)\b|sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{16,}|AIza[A-Za-z0-9_-]{16,})",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class MemoryEntry:
    id: int
    category: str
    title: str
    content: str
    updated_at: str


def is_sensitive_content(text: str) -> bool:
    return bool(_SECRET_RE.search(text or ""))


class MemoryStore:
    def __init__(self, path: Path | None = None):
        self.path = path or DB_PATH
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(self.path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_memories_cat_title ON memories(category, title)"
            )

    def remember(self, category: str, title: str, content: str) -> MemoryEntry:
        cat = category if category in CATEGORIES else "note"
        clean_title = (title or "").strip()[:120]
        clean_body = (content or "").strip()[:2000]
        if not clean_body:
            raise Refused("Provide content to remember.")
        if is_sensitive_content(clean_title + "\n" + clean_body):
            raise Refused("Sensitive credentials, tokens, or passwords cannot be saved to memory.")
        now = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT id FROM memories WHERE category = ? AND lower(title) = lower(?)",
                (cat, clean_title),
            ).fetchone()
            if existing and clean_title:
                conn.execute(
                    "UPDATE memories SET content = ?, updated_at = ? WHERE id = ?",
                    (clean_body, now, existing[0]),
                )
                row_id = existing[0]
            else:
                cur = conn.execute(
                    "INSERT INTO memories(category, title, content, updated_at) VALUES (?, ?, ?, ?)",
                    (cat, clean_title or clean_body[:48], clean_body, now),
                )
                row_id = int(cur.lastrowid)
        return MemoryEntry(row_id, cat, clean_title or clean_body[:48], clean_body, now)

    def recall(self, query: str = "", category: str = "", limit: int = 20) -> list[MemoryEntry]:
        q = (query or "").strip().lower()
        tokens = [t for t in re.split(r"\W+", q) if len(t) >= 2]
        with self._connect() as conn:
            if category and category in CATEGORIES:
                rows = conn.execute(
                    "SELECT id, category, title, content, updated_at FROM memories WHERE category = ? ORDER BY updated_at DESC, id DESC LIMIT 200",
                    (category,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, category, title, content, updated_at FROM memories ORDER BY updated_at DESC, id DESC LIMIT 200"
                ).fetchall()
        entries = [MemoryEntry(*r) for r in rows]
        if not tokens:
            return entries[:limit]
        tokens = set(tokens) - {"the", "and", "is", "what", "are", "my", "me", "to", "of", "for", "this", "how", "can", "you"}
        scored: list[tuple[int, MemoryEntry]] = []
        for entry in entries:
            hay = f"{entry.category} {entry.title} {entry.content}".lower()
            hits = len(tokens.intersection(re.findall(r"\w+", hay)))
            if hits:
                scored.append((hits, entry))
        scored.sort(key=lambda pair: (pair[0], pair[1].updated_at), reverse=True)
        return [e for _, e in scored[:limit]]

    def forget_id(self, entry_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM memories WHERE id = ?", (entry_id,))
            return cur.rowcount > 0

    def forget_matching(self, query: str) -> int:
        matches = self.recall(query, limit=10)
        if not matches:
            return 0
        with self._connect() as conn:
            ids = [(m.id,) for m in matches]
            conn.executemany("DELETE FROM memories WHERE id = ?", ids)
        return len(matches)

    def clear_all(self) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM memories")
            return cur.rowcount

    def export_json(self) -> str:
        items = [
            {
                "id": e.id,
                "category": e.category,
                "title": e.title,
                "content": e.content,
                "updated_at": e.updated_at,
            }
            for e in self.recall(limit=500)
        ]
        return json.dumps(items, indent=2)

    def export_markdown(self) -> str:
        items = self.recall(limit=500)
        if not items:
            return "# JARVIS Local Memory\n\n(No saved memories)"
        lines = ["# JARVIS Local Memory", ""]
        for e in items:
            lines.append(f"- **[{e.category}] {e.title}**: {e.content} _(updated {e.updated_at})_")
        return "\n".join(lines)
