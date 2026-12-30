"""Ollama client for generating and validating structured visual lessons."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any

from .checker import OLLAMA_HOST
from whiteboard import LECTURER_PROMPT

VALID_LAYOUTS = {"array", "flow", "bars", "concept"}

LESSON_PROMPT = LECTURER_PROMPT


def list_models() -> list[str]:
    req = urllib.request.Request(f"{OLLAMA_HOST}/api/tags", method="GET")
    with urllib.request.urlopen(req, timeout=4) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        return [m["name"] for m in data.get("models", []) if m.get("name")]


def _extract_json(raw: str) -> dict[str, Any]:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.I)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", raw, flags=re.S)
        if not match:
            raise ValueError("Ollama did not return valid JSON.")
        return json.loads(match.group(0))


def normalize_lesson(raw: dict[str, Any], fallback_title: str = "Visual Lesson") -> dict[str, Any]:
    title = str(raw.get("title") or fallback_title).strip()[:90]
    topic = str(raw.get("topic") or "General").strip()[:40]
    summary = str(raw.get("summary") or "").strip()[:240]
    scenes_in = raw.get("scenes")
    if not isinstance(scenes_in, list) or not scenes_in:
        raise ValueError("Lesson JSON must contain a non-empty 'scenes' list.")

    scenes: list[dict[str, Any]] = []
    for s in scenes_in[:12]:
        if not isinstance(s, dict):
            continue
        say = str(s.get("say") or "").strip()
        if not say:
            continue
        layout = str(s.get("layout") or "array").strip().lower()
        if layout not in VALID_LAYOUTS:
            layout = "array"

        raw_items = s.get("items") if isinstance(s.get("items"), list) else []
        items = [str(x)[:18] for x in raw_items[:10]]

        active = None
        if isinstance(s.get("active"), (list, tuple)) and len(s["active"]) == 2:
            try:
                lo, hi = int(s["active"][0]), int(s["active"][1])
                if items:
                    lo = max(0, min(lo, len(items) - 1))
                    hi = max(lo, min(hi, len(items) - 1))
                active = [lo, hi]
            except (ValueError, TypeError):
                active = None

        marks: dict[str, str] = {}
        if isinstance(s.get("marks"), dict):
            for k, v in s["marks"].items():
                try:
                    idx = int(k)
                except (ValueError, TypeError):
                    continue
                if items and 0 <= idx < len(items):
                    marks[str(idx)] = str(v)[:16]

        formula = str(s.get("formula") or "").strip()[:80]
        scenes.append(
            {
                "say": say,
                "layout": layout,
                "items": items,
                "active": active,
                "marks": marks,
                "formula": formula,
            }
        )

    if not scenes:
        raise ValueError("No valid scenes could be extracted from the lesson.")

    return {
        "title": title,
        "topic": topic,
        "summary": summary,
        "scenes": scenes,
    }


def generate_lesson(doubt: str, model: str = "llama3.2", timeout: int = 120) -> dict[str, Any]:
    body = json.dumps(
        {
            "model": model,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.35},
            "messages": [{"role": "user", "content": LESSON_PROMPT + doubt.strip()}],
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        f"{OLLAMA_HOST}/api/chat",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"Ollama returned HTTP {exc.code}: {detail or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Could not connect to Ollama at {OLLAMA_HOST}: {exc.reason}") from exc

    content = payload.get("message", {}).get("content", "")
    parsed = _extract_json(content)
    return normalize_lesson(parsed, fallback_title=doubt.strip()[:60])


def chat_reply(messages: list[dict[str, str]], model: str = "llama3.2", timeout: int = 90) -> str:
    body = json.dumps(
        {
            "model": model,
            "stream": False,
            "messages": messages,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{OLLAMA_HOST}/api/chat",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    return str(payload.get("message", {}).get("content", "")).strip()
