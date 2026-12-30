"""SQLite persistence for lessons, rendered videos, render jobs, and chat threads."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

DB_LOCK = threading.Lock()


class Database:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with DB_LOCK, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS videos (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    topic TEXT DEFAULT 'General',
                    summary TEXT DEFAULT '',
                    filename TEXT NOT NULL,
                    thumbnail TEXT,
                    duration REAL DEFAULT 0,
                    size_bytes INTEGER DEFAULT 0,
                    quality TEXT DEFAULT 'medium',
                    theme TEXT DEFAULT 'whiteboard',
                    voice TEXT DEFAULT 'en_US-lessac-medium',
                    model TEXT DEFAULT 'demo',
                    source TEXT DEFAULT 'pipeline',
                    engine TEXT DEFAULT 'whiteboard',
                    srt_filename TEXT,
                    lesson_json TEXT NOT NULL,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    stage TEXT DEFAULT 'queued',
                    progress INTEGER DEFAULT 0,
                    current_scene INTEGER DEFAULT 0,
                    total_scenes INTEGER DEFAULT 0,
                    message TEXT DEFAULT '',
                    error TEXT,
                    video_id TEXT,
                    logs_json TEXT DEFAULT '[]',
                    options_json TEXT DEFAULT '{}',
                    lesson_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chats (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    messages_json TEXT NOT NULL DEFAULT '[]',
                    updated_at REAL NOT NULL
                );
                """
            )

            # Safe schema migration for existing sky.db files
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(videos)").fetchall()}
            if "engine" not in cols:
                conn.execute("ALTER TABLE videos ADD COLUMN engine TEXT DEFAULT 'manim'")
            if "srt_filename" not in cols:
                conn.execute("ALTER TABLE videos ADD COLUMN srt_filename TEXT")

    # --- Videos ---
    def add_video(self, data: dict[str, Any]) -> dict[str, Any]:
        vid = data.get("id") or uuid.uuid4().hex[:12]
        now = time.time()
        with DB_LOCK, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO videos
                (id, title, topic, summary, filename, thumbnail, duration, size_bytes,
                 quality, theme, voice, model, source, engine, srt_filename, lesson_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    vid,
                    data["title"],
                    data.get("topic", "General"),
                    data.get("summary", ""),
                    data["filename"],
                    data.get("thumbnail"),
                    float(data.get("duration") or 0),
                    int(data.get("size_bytes") or 0),
                    data.get("quality", "medium"),
                    data.get("theme", "whiteboard"),
                    data.get("voice", "en_US-lessac-medium"),
                    data.get("model", "demo"),
                    data.get("source", "pipeline"),
                    data.get("engine", "whiteboard"),
                    data.get("srt_filename"),
                    json.dumps(data.get("lesson") or {}),
                    float(data.get("created_at") or now),
                ),
            )
        return self.get_video(vid)  # type: ignore[return-value]

    def list_videos(self) -> list[dict[str, Any]]:
        with DB_LOCK, self._connect() as conn:
            rows = conn.execute("SELECT * FROM videos ORDER BY created_at DESC").fetchall()
        return [self._row_to_video(r) for r in rows]

    def get_video(self, vid: str) -> dict[str, Any] | None:
        with DB_LOCK, self._connect() as conn:
            row = conn.execute("SELECT * FROM videos WHERE id = ?", (vid,)).fetchone()
        return self._row_to_video(row) if row else None

    def delete_video(self, vid: str) -> dict[str, Any] | None:
        existing = self.get_video(vid)
        if not existing:
            return None
        with DB_LOCK, self._connect() as conn:
            conn.execute("DELETE FROM videos WHERE id = ?", (vid,))
        return existing

    def _row_to_video(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "title": row["title"],
            "topic": row["topic"],
            "summary": row["summary"],
            "filename": row["filename"],
            "url": f"/media/videos/{row['filename']}",
            "thumbnail": f"/media/thumbs/{row['thumbnail']}" if row["thumbnail"] else None,
            "duration": row["duration"],
            "size_bytes": row["size_bytes"],
            "quality": row["quality"],
            "theme": row["theme"],
            "voice": row["voice"],
            "model": row["model"],
            "source": row["source"],
            "engine": row["engine"] if "engine" in row.keys() else "manim",
            "srt_filename": row["srt_filename"] if "srt_filename" in row.keys() else None,
            "srt_url": f"/media/subs/{row['srt_filename']}" if ("srt_filename" in row.keys() and row["srt_filename"]) else None,
            "lesson": json.loads(row["lesson_json"] or "{}"),
            "created_at": row["created_at"],
        }

    # --- Jobs ---
    def create_job(self, title: str, lesson: dict[str, Any], options: dict[str, Any]) -> dict[str, Any]:
        jid = uuid.uuid4().hex[:12]
        now = time.time()
        total = len(lesson.get("scenes") or [])
        with DB_LOCK, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO jobs
                (id, title, status, stage, progress, current_scene, total_scenes,
                 message, error, video_id, logs_json, options_json, lesson_json, created_at, updated_at)
                VALUES (?, ?, 'queued', 'queued', 0, 0, ?, 'Queued for rendering…', NULL, NULL, '[]', ?, ?, ?, ?)
                """,
                (jid, title, total, json.dumps(options), json.dumps(lesson), now, now),
            )
        return self.get_job(jid)  # type: ignore[return-value]

    def update_job(self, jid: str, log: str | None = None, **fields: Any) -> dict[str, Any] | None:
        with DB_LOCK, self._connect() as conn:
            row = conn.execute("SELECT logs_json FROM jobs WHERE id = ?", (jid,)).fetchone()
            if not row:
                return None
            logs = json.loads(row["logs_json"] or "[]")
            if log:
                ts = time.strftime("%H:%M:%S")
                logs.append(f"[{ts}] {log}")
                logs = logs[-200:]
            fields["logs_json"] = json.dumps(logs)
            fields["updated_at"] = time.time()
            cols = ", ".join(f"{k} = ?" for k in fields)
            conn.execute(f"UPDATE jobs SET {cols} WHERE id = ?", (*fields.values(), jid))
        return self.get_job(jid)

    def get_job(self, jid: str) -> dict[str, Any] | None:
        with DB_LOCK, self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (jid,)).fetchone()
        return self._row_to_job(row) if row else None

    def list_jobs(self, limit: int = 25) -> list[dict[str, Any]]:
        with DB_LOCK, self._connect() as conn:
            rows = conn.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [self._row_to_job(r) for r in rows]

    def _row_to_job(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "title": row["title"],
            "status": row["status"],
            "stage": row["stage"],
            "progress": row["progress"],
            "current_scene": row["current_scene"],
            "total_scenes": row["total_scenes"],
            "message": row["message"],
            "error": row["error"],
            "video_id": row["video_id"],
            "logs": json.loads(row["logs_json"] or "[]"),
            "options": json.loads(row["options_json"] or "{}"),
            "lesson": json.loads(row["lesson_json"] or "{}"),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    # --- Chats ---
    def save_chat(self, cid: str | None, title: str, messages: list[dict[str, Any]]) -> dict[str, Any]:
        chat_id = cid or uuid.uuid4().hex[:12]
        now = time.time()
        with DB_LOCK, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO chats (id, title, messages_json, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (chat_id, title[:80], json.dumps(messages), now),
            )
        return {"id": chat_id, "title": title[:80], "messages": messages, "updated_at": now}

    def list_chats(self) -> list[dict[str, Any]]:
        with DB_LOCK, self._connect() as conn:
            rows = conn.execute("SELECT * FROM chats ORDER BY updated_at DESC LIMIT 30").fetchall()
        return [
            {
                "id": r["id"],
                "title": r["title"],
                "message_count": len(json.loads(r["messages_json"] or "[]")),
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]

    def get_chat(self, cid: str) -> dict[str, Any] | None:
        with DB_LOCK, self._connect() as conn:
            row = conn.execute("SELECT * FROM chats WHERE id = ?", (cid,)).fetchone()
        if not row:
            return None
        return {
            "id": row["id"],
            "title": row["title"],
            "messages": json.loads(row["messages_json"] or "[]"),
            "updated_at": row["updated_at"],
        }

    def delete_chat(self, cid: str) -> bool:
        with DB_LOCK, self._connect() as conn:
            cur = conn.execute("DELETE FROM chats WHERE id = ?", (cid,))
        return cur.rowcount > 0
