"""Whiteboard Lesson Video Generator

Pipeline:
  1. Student asks a doubt       -> CLI argument, interactive terminal prompt, or Sky Studio web app
  2. Ollama + teaching agent    -> Lecturer prompt plans structured whiteboard scenes (JSON)
  3. Whiteboard animation       -> Python (Pillow) draws animated text, boxes, arrows, bars & marks
  4. Voice + subtitles          -> Piper if installed, otherwise FFmpeg's voice (flite), plus .srt subtitles
  5. Final MP4                  -> FFmpeg encodes & joins every scene into a web-ready MP4

Usage:
  python whiteboard.py "Explain binary search"
  python whiteboard.py                         # asks for your doubt in the terminal
  python whiteboard.py --demo                  # offline Binary Search demo lesson
  python whiteboard.py --theme chalkboard "How do clouds form?"
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import urllib.error
import urllib.request
import wave
from pathlib import Path
from typing import Any, Callable

OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2")
DEFAULT_VOICE = "en_US-lessac-medium"
ROOT_DIR = Path(__file__).resolve().parent
VOICES_DIR = ROOT_DIR / "voices"

QUALITY_PRESETS = {
    "low": (854, 480, 15),
    "medium": (1280, 720, 24),
    "high": (1920, 1080, 30),
}

BOARD_THEMES: dict[str, dict[str, str]] = {
    "whiteboard": {
        "outer": "#d7e2ec",
        "board": "#fbfcfd",
        "grid": "#e5ebf2",
        "frame": "#9fb1c4",
        "ink": "#16202e",
        "soft": "#4e6076",
        "card": "#ffffff",
        "card_border": "#8ea6bf",
        "accent": "#0b6bcb",
        "accent_ink": "#ffffff",
        "accent_soft": "#e0efff",
        "mark": "#d93848",
        "mark_bg": "#fdecef",
        "green": "#15803d",
        "note_bg": "#fff9db",
        "note_border": "#e7c95f",
        "sub_bg": "#152236",
        "sub_ink": "#f4f8ff",
        "tray": "#bccad8",
    },
    "chalkboard": {
        "outer": "#4a3728",
        "board": "#1b3a2f",
        "grid": "#24483b",
        "frame": "#7a5c43",
        "ink": "#f5f5ef",
        "soft": "#bfd2c8",
        "card": "#234a3c",
        "card_border": "#8fb5a4",
        "accent": "#f4c95d",
        "accent_ink": "#17241e",
        "accent_soft": "#2c5b49",
        "mark": "#ff8b7b",
        "mark_bg": "#4d2f2b",
        "green": "#7ae582",
        "note_bg": "#214637",
        "note_border": "#a4d4ae",
        "sub_bg": "#0f221b",
        "sub_ink": "#f8faf5",
        "tray": "#6b4f3a",
    },
    "navy": {
        "outer": "#0a172d",
        "board": "#10264a",
        "grid": "#173462",
        "frame": "#355587",
        "ink": "#f4f8ff",
        "soft": "#b8c9e6",
        "card": "#173463",
        "card_border": "#6388c2",
        "accent": "#0071e3",
        "accent_ink": "#ffffff",
        "accent_soft": "#1e4b8a",
        "mark": "#55c2ff",
        "mark_bg": "#103b66",
        "green": "#4ade80",
        "note_bg": "#0c1f3d",
        "note_border": "#38bdf8",
        "sub_bg": "#071429",
        "sub_ink": "#f8fbff",
        "tray": "#244170",
    },
    "sky": {
        "outer": "#0e315c",
        "board": "#16467e",
        "grid": "#1f5696",
        "frame": "#5c96d1",
        "ink": "#ffffff",
        "soft": "#d4e7fc",
        "card": "#1e5596",
        "card_border": "#88bff2",
        "accent": "#38bdf8",
        "accent_ink": "#092544",
        "accent_soft": "#2466b0",
        "mark": "#fde047",
        "mark_bg": "#214f8a",
        "green": "#86efac",
        "note_bg": "#0f3563",
        "note_border": "#7dd3fc",
        "sub_bg": "#0a2547",
        "sub_ink": "#ffffff",
        "tray": "#2f6db0",
    },
}

LECTURER_PROMPT = """You are an engaging university lecturer teaching at a whiteboard.
A student just asked a doubt. Plan a clear, visual, step-by-step whiteboard lecture.
Reply ONLY with valid JSON matching this exact schema:
{
  "title": "Short whiteboard lesson title",
  "topic": "Subject area (e.g., Algorithms, Science, Math)",
  "summary": "One crisp takeaway sentence for the intro board",
  "scenes": [
    {
      "say": "1 to 2 natural spoken sentences the lecturer says aloud.",
      "layout": "array | flow | bars | concept",
      "items": ["short label 1", "short label 2"],
      "active": [0, 2],
      "marks": {"0": "short pointer label"},
      "formula": "Optional short note, equation, or key rule to write in a yellow highlight box"
    }
  ]
}
Lecturer guidelines:
- Use 4 to 7 scenes that build logically on the whiteboard.
- Start with the intuition, then trace ONE concrete small example step-by-step.
- Double-check every single index, value, and calculation before outputting.
- Keep `items` short (at most 9 items, each <= 16 chars) so they fit cleanly on the board.
- Use `layout: "array"` for lists/arrays/algorithm traces, `"flow"` for processes, `"bars"` for comparisons/sizes, and `"concept"` for big ideas.
- Use `active` ([firstIndex, lastIndex]) to dim eliminated items and `marks` to circle/highlight key pointers (e.g., "low", "mid", "high", "swap", "found").

Student doubt: """

DEMO_LESSON: dict[str, Any] = {
    "title": "Binary search: find 38",
    "topic": "Algorithms",
    "summary": "Halve a sorted array on each step to find 38 in O(log n) time.",
    "scenes": [
        {
            "say": "Binary search finds a value in a sorted list by checking the middle first. Let us look for 38.",
            "layout": "array",
            "items": [3, 7, 11, 15, 19, 23, 31, 38, 42],
            "active": [0, 8],
            "marks": {},
            "formula": "target = 38  |  sorted list of 9 values",
        },
        {
            "say": "Low marks the first position, high marks the last, and mid is halfway. The middle value is 19.",
            "layout": "array",
            "items": [3, 7, 11, 15, 19, 23, 31, 38, 42],
            "active": [0, 8],
            "marks": {"0": "low", "4": "mid", "8": "high"},
            "formula": "mid = (0 + 8) // 2 = 4  ->  A[4] = 19",
        },
        {
            "say": "38 is bigger than 19, so we cross out the left half. The new middle value is 31.",
            "layout": "array",
            "items": [3, 7, 11, 15, 19, 23, 31, 38, 42],
            "active": [5, 8],
            "marks": {"5": "low", "6": "mid", "8": "high"},
            "formula": "38 > 19  ->  low = 5, mid = 6  ->  A[6] = 31",
        },
        {
            "say": "38 is bigger than 31, so we move right once more. The middle value is 38. Found it!",
            "layout": "array",
            "items": [3, 7, 11, 15, 19, 23, 31, 38, 42],
            "active": [7, 8],
            "marks": {"7": "found!", "8": "high"},
            "formula": "38 > 31  ->  A[7] = 38  (Found in 3 checks!)",
        },
        {
            "say": "Each comparison cuts the remaining search space in half, so binary search runs in logarithmic time.",
            "layout": "bars",
            "items": ["9", "4", "2", "1"],
            "active": [0, 3],
            "marks": {"0": "Start", "1": "Check 1", "2": "Check 2", "3": "Found"},
            "formula": "Time: O(log n)  |  Space: O(1)",
        },
    ],
}


# ---------------------------------------------------------------------------
# Tool discovery (Ollama, Pillow, Piper, FFmpeg, FFmpeg flite voice)
# ---------------------------------------------------------------------------
def find_ffmpeg() -> str | None:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def find_ffprobe() -> str | None:
    exe = shutil.which("ffprobe")
    if exe:
        return exe
    ffmpeg = find_ffmpeg()
    if ffmpeg:
        cand = Path(ffmpeg).with_name("ffprobe.exe" if os.name == "nt" else "ffprobe")
        if cand.exists():
            return str(cand)
    return None


def ffmpeg_has_flite(ffmpeg_exe: str | None = None) -> bool:
    exe = ffmpeg_exe or find_ffmpeg()
    if not exe:
        return False
    try:
        res = subprocess.run([exe, "-filters"], capture_output=True, text=True, timeout=6)
        return " flite " in (res.stdout or "")
    except Exception:
        return False


def find_piper_voices() -> list[dict[str, str]]:
    search_dirs = [
        VOICES_DIR,
        ROOT_DIR,
        Path.home() / ".local" / "share" / "piper",
        Path.home() / "piper",
    ]
    found: dict[str, dict[str, str]] = {}
    for d in search_dirs:
        if not d.exists():
            continue
        for onnx in d.rglob("*.onnx"):
            name = onnx.stem
            if name not in found:
                found[name] = {"name": name, "path": str(onnx)}
    return list(found.values())


def piper_available() -> bool:
    if shutil.which("piper"):
        return True
    try:
        import importlib.util

        return importlib.util.find_spec("piper") is not None
    except Exception:
        return False


def _resolve_voice_arg(voice: str) -> str:
    for v in find_piper_voices():
        if v["name"] == voice or v["path"] == voice:
            return v["path"]
    return voice


# ---------------------------------------------------------------------------
# Teaching Agent (Ollama with lecturer prompt)
# ---------------------------------------------------------------------------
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


def ask_lecturer(doubt: str, model: str = DEFAULT_MODEL, timeout: int = 120) -> dict[str, Any]:
    body = json.dumps(
        {
            "model": model,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.35},
            "messages": [{"role": "user", "content": LECTURER_PROMPT + doubt.strip()}],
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
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Could not reach Ollama at {OLLAMA_HOST}: {exc.reason}") from exc

    content = payload.get("message", {}).get("content", "")
    parsed = _extract_json(content)
    if not parsed.get("scenes"):
        raise ValueError("Teaching agent returned no scenes.")
    return parsed


# ---------------------------------------------------------------------------
# Voice Synthesis: Piper -> FFmpeg voice (flite) -> Windows SAPI -> silence
# ---------------------------------------------------------------------------
def _write_silence_wav(out_wav: Path, seconds: float = 3.0, rate: int = 22050) -> None:
    frames = max(1, int(seconds * rate))
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"\x00\x00" * frames)


def _wav_duration(wav_path: Path) -> float:
    with wave.open(str(wav_path), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate() or 22050)


def _synth_piper(text: str, out_wav: Path, voice: str, speed: float = 1.0) -> None:
    cli = shutil.which("piper")
    base = [cli] if cli else [sys.executable, "-m", "piper"]
    model_arg = _resolve_voice_arg(voice)
    length_scale = max(0.65, min(1.5, 1.0 / max(0.5, speed)))
    res = subprocess.run(
        [*base, "-m", model_arg, "--length_scale", f"{length_scale:.2f}", "-f", str(out_wav)],
        input=text,
        capture_output=True,
        text=True,
        timeout=90,
    )
    if res.returncode != 0 or not out_wav.exists():
        res2 = subprocess.run(
            [*base, "-m", model_arg, "-f", str(out_wav), "--", text],
            capture_output=True,
            text=True,
            timeout=90,
        )
        if res2.returncode != 0 or not out_wav.exists():
            raise RuntimeError((res.stderr or res2.stderr or "Piper failed").strip()[:300])


def _synth_ffmpeg_voice(ffmpeg_exe: str, text: str, out_wav: Path) -> None:
    safe = (
        text.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace("\n", " ")
        .replace('"', "")
    )
    cmd = [
        ffmpeg_exe,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"flite=text='{safe}':voice=slt",
        "-ar",
        "22050",
        "-ac",
        "1",
        str(out_wav),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if res.returncode != 0 or not out_wav.exists():
        raise RuntimeError((res.stderr or "FFmpeg flite filter unavailable").strip()[-300:])


def _synth_windows_sapi(text: str, out_wav: Path, speed: float = 1.0) -> None:
    if os.name != "nt":
        raise RuntimeError("Windows SAPI only available on Windows.")
    rate = max(-6, min(6, int(round((speed - 1.0) * 6))))
    clean_text = text.replace("'", "''").replace("\n", " ")
    wav_escaped = str(out_wav).replace("'", "''")
    ps = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.Rate = {rate}; "
        f"$s.SetOutputToWaveFile('{wav_escaped}'); "
        f"$s.Speak('{clean_text}'); "
        "$s.Dispose()"
    )
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=60)
    if res.returncode != 0 or not out_wav.exists() or out_wav.stat().st_size < 100:
        raise RuntimeError((res.stderr or "Windows speech synthesis failed").strip()[:250])


def synthesize_voice(
    text: str,
    out_wav: Path,
    ffmpeg_exe: str,
    voice: str = DEFAULT_VOICE,
    speed: float = 1.0,
) -> tuple[float, str]:
    """Generate voice WAV. Priority: Piper -> FFmpeg voice (flite) -> Windows SAPI -> silence."""
    # 1. Piper (if installed and model exists)
    if piper_available() and (find_piper_voices() or Path(voice).exists()):
        try:
            _synth_piper(text, out_wav, voice, speed=speed)
            return _wav_duration(out_wav), "piper"
        except Exception:
            pass

    # 2. FFmpeg's built-in flite voice
    if ffmpeg_has_flite(ffmpeg_exe):
        try:
            _synth_ffmpeg_voice(ffmpeg_exe, text, out_wav)
            return _wav_duration(out_wav), "ffmpeg-flite"
        except Exception:
            pass

    # 3. Windows SpeechSynthesizer fallback (ensures real spoken audio on Windows)
    if os.name == "nt":
        try:
            _synth_windows_sapi(text, out_wav, speed=speed)
            return _wav_duration(out_wav), "windows-sapi"
        except Exception:
            pass

    # 4. Timed silent track fallback
    est = max(3.5, len(text.split()) / 2.3 + 0.8)
    _write_silence_wav(out_wav, seconds=est)
    return est, "silence"


# ---------------------------------------------------------------------------
# Subtitles (.srt)
# ---------------------------------------------------------------------------
def _fmt_srt_time(seconds: float) -> str:
    ms = int(round(max(0.0, seconds) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1_000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(entries: list[tuple[float, float, str]], out_srt: Path) -> None:
    lines: list[str] = []
    for idx, (start, end, text) in enumerate(entries, start=1):
        wrapped = "\n".join(textwrap.wrap(text.strip(), width=54)[:3])
        lines.append(f"{idx}\n{_fmt_srt_time(start)} --> {_fmt_srt_time(end)}\n{wrapped}\n")
    out_srt.parent.mkdir(parents=True, exist_ok=True)
    out_srt.write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------------------
# Pillow Whiteboard Renderer
# ---------------------------------------------------------------------------
def _load_font(size: int, bold: bool = False):
    from PIL import ImageFont

    candidates = (
        [
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\calibrib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\calibri.ttf",
            r"C:\Windows\Fonts\arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _hex(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _blend(c1: str, c2: str, t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    r1, g1, b1 = _hex(c1)
    r2, g2, b2 = _hex(c2)
    return (
        int(r1 + (r2 - r1) * t),
        int(g1 + (g2 - g1) * t),
        int(b1 + (b2 - b1) * t),
    )


def _ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def _draw_board_bg(width: int, height: int, theme: dict[str, str]):
    """Build reusable clean whiteboard surface with frame, dot grid, and marker tray."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (width, height), _hex(theme["outer"]))
    draw = ImageDraw.Draw(img)

    pad = max(14, int(width * 0.016))
    board_rect = (pad, pad, width - pad, height - pad - int(height * 0.012))
    radius = max(14, int(width * 0.014))

    # Subtle outer board shadow + crisp aluminum/wood frame + board face
    draw.rounded_rectangle(
        (board_rect[0] + 4, board_rect[1] + 5, board_rect[2] + 4, board_rect[3] + 5),
        radius=radius,
        fill=_blend(theme["outer"], "#000000", 0.14),
    )
    draw.rounded_rectangle(board_rect, radius=radius, fill=_hex(theme["board"]), outline=_hex(theme["frame"]), width=max(3, width // 320))

    # Dry-erase subtle dot grid inside the board
    grid_step = max(28, width // 36)
    dot_color = _hex(theme["grid"])
    dot_r = max(1, width // 960)
    for gx in range(board_rect[0] + grid_step, board_rect[2] - 12, grid_step):
        for gy in range(board_rect[1] + grid_step, board_rect[3] - 16, grid_step):
            draw.ellipse((gx - dot_r, gy - dot_r, gx + dot_r, gy + dot_r), fill=dot_color)

    # Bottom marker tray accent
    tray_w = int(width * 0.24)
    tray_h = max(7, height // 85)
    tx0 = (width - tray_w) // 2
    ty0 = board_rect[3] - tray_h // 2
    draw.rounded_rectangle((tx0, ty0, tx0 + tray_w, ty0 + tray_h), radius=tray_h // 2, fill=_hex(theme["tray"]))
    # Tiny dry-erase markers sitting on tray
    for i, mcol in enumerate(["#0b6bcb", "#d93848", "#15803d"]):
        mx = tx0 + int(tray_w * 0.14) + i * max(34, tray_w // 6)
        mw = max(22, tray_w // 9)
        draw.rounded_rectangle((mx, ty0 - 4, mx + mw, ty0 + 2), radius=3, fill=_hex(mcol))

    return img, board_rect


def _draw_centered_text(draw, text: str, cx: int, cy: int, font, fill) -> tuple[int, int, int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x = cx - tw // 2
    y = cy - th // 2 - bbox[1]
    draw.text((x, y), text, font=font, fill=fill)
    return (x, y + bbox[1], x + tw, y + bbox[1] + th)


def _fit_font(draw, text: str, max_w: int, start_size: int, bold: bool = True, min_size: int = 12):
    size = start_size
    while size > min_size:
        font = _load_font(size, bold=bold)
        bbox = draw.textbbox((0, 0), text, font=font)
        if bbox[2] - bbox[0] <= max_w:
            return font
        size -= 2
    return _load_font(min_size, bold=bold)


def _draw_scene_visual(draw, width: int, height: int, scene: dict[str, Any], theme: dict[str, str], t: float, s: float) -> None:
    items = [str(x) for x in (scene.get("items") or [])][:10]
    if not items:
        return

    layout = str(scene.get("layout") or "array").lower()
    active = scene.get("active")
    lo, hi = (
        (int(active[0]), int(active[1]))
        if isinstance(active, (list, tuple)) and len(active) == 2
        else (0, len(items) - 1)
    )
    marks = scene.get("marks") if isinstance(scene.get("marks"), dict) else {}

    n = len(items)
    stage_left = int(width * 0.08)
    stage_right = int(width * 0.92)
    stage_w = stage_right - stage_left
    cy = int(height * 0.46)

    if layout == "bars":
        nums = []
        for x in items:
            digits = "".join(ch for ch in x if ch.isdigit() or ch == ".")
            try:
                nums.append(max(0.5, float(digits)))
            except ValueError:
                nums.append(1.0)
        max_num = max(nums) if nums else 1.0
        gap = max(18, int(36 * s))
        bar_w = min(int(128 * s), max(46, (stage_w - gap * (n - 1)) // n))
        total_w = bar_w * n + gap * (n - 1)
        x0 = (width - total_w) // 2
        base_y = int(height * 0.61)
        max_h = int(height * 0.28)
        val_font = _load_font(max(16, int(24 * s)), bold=True)
        mark_font = _load_font(max(13, int(19 * s)), bold=True)

        for i, (label, num) in enumerate(zip(items, nums)):
            p = _ease_out_cubic((t - 0.18 - i * 0.09) / 0.55)
            if p <= 0:
                continue
            is_act = lo <= i <= hi
            mark = marks.get(str(i))
            bh = max(int(16 * s), int(max_h * (num / max_num) * p))
            bx = x0 + i * (bar_w + gap)
            by = base_y - bh
            fill_c = theme["accent"] if (mark or is_act) else theme["card"]
            fill = _hex(fill_c) if is_act or mark else _blend(theme["board"], theme["card_border"], 0.28)
            outline = _hex(theme["mark"]) if mark else _hex(theme["card_border"])
            draw.rounded_rectangle((bx, by, bx + bar_w, base_y), radius=int(10 * s), fill=fill, outline=outline, width=max(2, int(2.5 * s)))
            if p > 0.4:
                _draw_centered_text(draw, label, bx + bar_w // 2, by - int(20 * s), val_font, _hex(theme["ink"]))
            if mark and p > 0.55:
                _draw_centered_text(draw, str(mark), bx + bar_w // 2, base_y + int(22 * s), mark_font, _hex(theme["mark"] if theme["board"] == "#fbfcfd" else theme["accent"]))
        return

    if layout == "flow":
        arrow_w = max(24, int(42 * s))
        gap = max(6, int(10 * s))
        card_w = min(int(230 * s), max(84, (stage_w - (arrow_w + gap * 2) * (n - 1)) // n))
        card_h = int(104 * s)
        total_w = card_w * n + (arrow_w + gap * 2) * (n - 1)
        x = (width - total_w) // 2
        mark_font = _load_font(max(13, int(18 * s)), bold=True)

        for i, label in enumerate(items):
            p = _ease_out_cubic((t - 0.15 - i * 0.11) / 0.5)
            if p <= 0:
                continue
            is_act = lo <= i <= hi
            mark = marks.get(str(i))
            dy = int((1.0 - p) * 26 * s)
            y0, y1 = cy - card_h // 2 + dy, cy + card_h // 2 + dy
            fill_hex = theme["accent"] if mark else (theme["card"] if is_act else theme["board"])
            txt_hex = theme["accent_ink"] if mark else (theme["ink"] if is_act else theme["soft"])
            border_hex = theme["mark"] if mark else theme["card_border"]
            fill = _hex(fill_hex) if is_act or mark else _blend(theme["board"], theme["card_border"], 0.12)
            draw.rounded_rectangle((x, y0, x + card_w, y1), radius=int(18 * s), fill=fill, outline=_hex(border_hex), width=max(2, int(3 * s)))
            font = _fit_font(draw, label, card_w - int(22 * s), max(16, int(25 * s)), bold=True)
            _draw_centered_text(draw, label, x + card_w // 2, (y0 + y1) // 2, font, _hex(txt_hex))
            if mark and p > 0.65:
                _draw_centered_text(draw, str(mark), x + card_w // 2, y1 + int(24 * s), mark_font, _hex(theme["mark"]))
            if i < n - 1:
                ap = _ease_out_cubic((t - 0.30 - i * 0.11) / 0.35)
                if ap > 0:
                    ax0 = x + card_w + gap
                    ax1 = ax0 + int(arrow_w * ap)
                    ay = cy
                    draw.line((ax0, ay, ax1, ay), fill=_hex(theme["soft"]), width=max(2, int(3.5 * s)))
                    if ap > 0.7:
                        ah = max(6, int(8 * s))
                        draw.polygon([(ax1 + 2, ay), (ax1 - ah, ay - ah), (ax1 - ah, ay + ah)], fill=_hex(theme["soft"]))
            x += card_w + arrow_w + gap * 2
        return

    if layout == "concept":
        gap = max(16, int(28 * s))
        card_w = min(int(260 * s), max(98, (stage_w - gap * (n - 1)) // n))
        card_h = int(124 * s)
        total_w = card_w * n + gap * (n - 1)
        x0 = (width - total_w) // 2
        mark_font = _load_font(max(13, int(18 * s)), bold=True)

        for i, label in enumerate(items):
            p = _ease_out_cubic((t - 0.15 - i * 0.1) / 0.5)
            if p <= 0:
                continue
            is_act = lo <= i <= hi
            mark = marks.get(str(i))
            dy = int((1.0 - p) * 28 * s)
            bx = x0 + i * (card_w + gap)
            y0, y1 = cy - card_h // 2 + dy, cy + card_h // 2 + dy
            fill_hex = theme["accent"] if mark else theme["card"]
            txt_hex = theme["accent_ink"] if mark else (theme["ink"] if is_act else theme["soft"])
            border_hex = theme["mark"] if mark else theme["card_border"]
            fill = _hex(fill_hex) if is_act or mark else _blend(theme["board"], theme["card_border"], 0.12)
            # Soft offset card shadow for whiteboard sticky-card feel
            if is_act or mark:
                draw.rounded_rectangle((bx + 4, y0 + 5, bx + card_w + 4, y1 + 5), radius=int(20 * s), fill=_blend(theme["board"], "#000000", 0.08))
            draw.rounded_rectangle((bx, y0, bx + card_w, y1), radius=int(20 * s), fill=fill, outline=_hex(border_hex), width=max(2, int(3 * s)))
            font = _fit_font(draw, label, card_w - int(24 * s), max(16, int(26 * s)), bold=True)
            _draw_centered_text(draw, label, bx + card_w // 2, (y0 + y1) // 2, font, _hex(txt_hex))
            if mark and p > 0.65:
                _draw_centered_text(draw, str(mark), bx + card_w // 2, y1 + int(24 * s), mark_font, _hex(theme["mark"]))
        return

    # Default: array / boxes
    gap = max(10, int(16 * s))
    box_w = min(int(122 * s), max(54, (stage_w - gap * (n - 1)) // n))
    box_h = int(96 * s)
    total_w = box_w * n + gap * (n - 1)
    x0 = (width - total_w) // 2
    idx_font = _load_font(max(11, int(15 * s)), bold=False)
    mark_font = _load_font(max(13, int(19 * s)), bold=True)

    for i, label in enumerate(items):
        p = _ease_out_cubic((t - 0.12 - i * 0.06) / 0.45)
        if p <= 0:
            continue
        is_act = lo <= i <= hi
        mark = marks.get(str(i))
        dy = int((1.0 - p) * 22 * s)
        bx = x0 + i * (box_w + gap)
        y0, y1 = cy - box_h // 2 + dy, cy + box_h // 2 + dy

        # Small index label above box
        _draw_centered_text(draw, str(i), bx + box_w // 2, y0 - int(18 * s), idx_font, _hex(theme["soft"]))

        if mark:
            fill = _hex(theme["accent"])
            outline = _hex(theme["mark"])
            txt_color = _hex(theme["accent_ink"])
            lw = max(3, int(4 * s))
        elif is_act:
            fill = _hex(theme["card"])
            outline = _hex(theme["card_border"])
            txt_color = _hex(theme["ink"])
            lw = max(2, int(2.6 * s))
        else:
            fill = _blend(theme["board"], theme["card_border"], 0.12)
            outline = _blend(theme["board"], theme["card_border"], 0.35)
            txt_color = _blend(theme["board"], theme["soft"], 0.45)
            lw = max(1, int(1.8 * s))

        draw.rounded_rectangle((bx, y0, bx + box_w, y1), radius=int(14 * s), fill=fill, outline=outline, width=lw)

        # Cross out inactive boxes subtly like a lecturer's dry-erase marker
        if not is_act and p > 0.7:
            draw.line((bx + 8, y1 - 8, bx + box_w - 8, y0 + 8), fill=_blend(theme["board"], theme["mark"], 0.35), width=max(2, int(2.5 * s)))

        font = _fit_font(draw, label, box_w - int(16 * s), max(16, int(30 * s)), bold=True)
        _draw_centered_text(draw, label, bx + box_w // 2, (y0 + y1) // 2, font, txt_color)

        if mark and p > 0.6:
            # Upward pointer triangle + pill tag
            tip_y = y1 + int(8 * s)
            draw.polygon([(bx + box_w // 2, tip_y), (bx + box_w // 2 - int(7 * s), tip_y + int(10 * s)), (bx + box_w // 2 + int(7 * s), tip_y + int(10 * s))], fill=_hex(theme["mark"]))
            _draw_centered_text(draw, str(mark), bx + box_w // 2, y1 + int(32 * s), mark_font, _hex(theme["mark"]))


def render_intro_clip(
    lesson: dict[str, Any],
    ffmpeg_exe: str,
    out_mp4: Path,
    theme_name: str = "whiteboard",
    quality: str = "medium",
    seconds: float = 2.6,
) -> None:
    from PIL import ImageDraw

    width, height, fps = QUALITY_PRESETS.get(quality, QUALITY_PRESETS["medium"])
    s = width / 1280.0
    theme = BOARD_THEMES.get(theme_name, BOARD_THEMES["whiteboard"])
    base_bg, _ = _draw_board_bg(width, height, theme)

    topic = str(lesson.get("topic") or "WHITEBOARD LESSON").upper()
    title = str(lesson.get("title") or "Visual Lesson")
    summary = str(lesson.get("summary") or "")

    total_frames = max(1, int(round(seconds * fps)))
    cmd = [
        ffmpeg_exe, "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{width}x{height}", "-pix_fmt", "rgb24", "-r", str(fps),
        "-i", "-",
        "-f", "lavfi", "-i", "anullsrc=channel_layout=mono:sample_rate=22050",
        "-t", f"{seconds:.3f}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast", "-crf", "22",
        "-c:a", "aac", "-b:a", "128k", "-shortest",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for f in range(total_frames):
            t = f / float(fps)
            img = base_bg.copy()
            draw = ImageDraw.Draw(img)

            p = _ease_out_cubic(t / 0.65)
            # Topic pill
            topic_font = _load_font(max(14, int(20 * s)), bold=True)
            tb = draw.textbbox((0, 0), topic, font=topic_font)
            tw = (tb[2] - tb[0]) + int(34 * s)
            th = (tb[3] - tb[1]) + int(16 * s)
            ty = int(height * 0.30) + int((1 - p) * 18 * s)
            draw.rounded_rectangle((width // 2 - tw // 2, ty, width // 2 + tw // 2, ty + th), radius=th // 2, fill=_hex(theme["accent_soft"]), outline=_hex(theme["accent"]), width=2)
            _draw_centered_text(draw, topic, width // 2, ty + th // 2, topic_font, _hex(theme["accent"] if theme_name == "whiteboard" else theme["ink"]))

            # Title
            t_font = _fit_font(draw, title, int(width * 0.8), max(28, int(56 * s)), bold=True)
            _draw_centered_text(draw, title, width // 2, int(height * 0.45) + int((1 - p) * 20 * s), t_font, _hex(theme["ink"]))

            # Animated marker underline swipe
            line_p = _ease_out_cubic((t - 0.25) / 0.55)
            if line_p > 0:
                lw = int(width * 0.32 * line_p)
                ly = int(height * 0.53)
                draw.rounded_rectangle((width // 2 - lw // 2, ly, width // 2 + lw // 2, ly + max(5, int(7 * s))), radius=4, fill=_hex(theme["accent"]))

            # Summary
            if summary and t > 0.35:
                s_font = _load_font(max(15, int(25 * s)), bold=False)
                lines = textwrap.wrap(summary, width=58)[:2]
                for li, ln in enumerate(lines):
                    _draw_centered_text(draw, ln, width // 2, int(height * 0.62) + li * int(34 * s), s_font, _hex(theme["soft"]))

            proc.stdin.write(img.tobytes())
    finally:
        proc.stdin.close()
    _, err = proc.communicate(timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg intro encode failed: {(err or b'').decode('utf-8', errors='ignore')[-400:]}")


def render_scene_clip(
    scene: dict[str, Any],
    lesson_title: str,
    scene_idx: int,
    scene_total: int,
    wav_path: Path,
    seconds: float,
    ffmpeg_exe: str,
    out_mp4: Path,
    theme_name: str = "whiteboard",
    quality: str = "medium",
) -> None:
    """Render one animated whiteboard scene via Pillow piped straight into FFmpeg."""
    from PIL import ImageDraw

    width, height, fps = QUALITY_PRESETS.get(quality, QUALITY_PRESETS["medium"])
    s = width / 1280.0
    theme = BOARD_THEMES.get(theme_name, BOARD_THEMES["whiteboard"])
    base_bg, board_rect = _draw_board_bg(width, height, theme)

    total_frames = max(1, int(round(seconds * fps)))
    title_font = _fit_font(ImageDraw.Draw(base_bg), lesson_title, int(width * 0.72), max(20, int(34 * s)), bold=True)
    badge_font = _load_font(max(12, int(17 * s)), bold=True)
    formula_font = _fit_font(ImageDraw.Draw(base_bg), str(scene.get("formula") or " "), int(width * 0.76), max(15, int(23 * s)), bold=True)
    sub_font = _load_font(max(14, int(22 * s)), bold=False)

    say_text = str(scene.get("say") or "").strip()
    sub_lines = textwrap.wrap(say_text, width=68)[:2]
    formula = str(scene.get("formula") or "").strip()

    cmd = [
        ffmpeg_exe, "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{width}x{height}", "-pix_fmt", "rgb24", "-r", str(fps),
        "-i", "-",
        "-i", str(wav_path),
        "-t", f"{seconds:.3f}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast", "-crf", "22",
        "-c:a", "aac", "-b:a", "128k", "-ar", "22050", "-ac", "1",
        "-shortest",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for f in range(total_frames):
            t = f / float(fps)
            img = base_bg.copy()
            draw = ImageDraw.Draw(img)

            # Top title + step counter badge
            top_y = board_rect[1] + int(36 * s)
            draw.text((board_rect[0] + int(34 * s), top_y - int(18 * s)), lesson_title, font=title_font, fill=_hex(theme["ink"]))

            step_txt = f"Step {scene_idx + 1} / {scene_total}"
            sb = draw.textbbox((0, 0), step_txt, font=badge_font)
            sw, sh = sb[2] - sb[0] + int(24 * s), sb[3] - sb[1] + int(12 * s)
            sx1 = board_rect[2] - int(32 * s)
            sx0 = sx1 - sw
            sy0 = top_y - sh // 2
            draw.rounded_rectangle((sx0, sy0, sx1, sy0 + sh), radius=sh // 2, fill=_hex(theme["accent_soft"]), outline=_hex(theme["accent"]), width=2)
            _draw_centered_text(draw, step_txt, (sx0 + sx1) // 2, sy0 + sh // 2, badge_font, _hex(theme["accent"] if theme_name == "whiteboard" else theme["ink"]))

            # Animated marker underline beneath header
            hdr_p = _ease_out_cubic(t / 0.45)
            ul_y = board_rect[1] + int(68 * s)
            ul_x0 = board_rect[0] + int(34 * s)
            ul_w = int((board_rect[2] - board_rect[0] - int(68 * s)) * hdr_p)
            draw.line((ul_x0, ul_y, ul_x0 + ul_w, ul_y), fill=_hex(theme["accent"]), width=max(2, int(3 * s)))

            # Visual whiteboard diagram
            _draw_scene_visual(draw, width, height, scene, theme, t, s)

            # Optional yellow sticky / formula highlight box
            if formula and t > 0.45:
                fp = _ease_out_cubic((t - 0.45) / 0.4)
                fb = draw.textbbox((0, 0), formula, font=formula_font)
                fw = min(int(width * 0.84), (fb[2] - fb[0]) + int(46 * s))
                fh = (fb[3] - fb[1]) + int(22 * s)
                fy = int(height * 0.70) + int((1.0 - fp) * 14 * s)
                fx0 = width // 2 - fw // 2
                draw.rounded_rectangle((fx0, fy, fx0 + fw, fy + fh), radius=int(12 * s), fill=_hex(theme["note_bg"]), outline=_hex(theme["note_border"]), width=max(2, int(2.5 * s)))
                _draw_centered_text(draw, formula, width // 2, fy + fh // 2, formula_font, _hex(theme["ink"]))

            # Crisp subtitle bar at bottom of whiteboard
            if sub_lines:
                sub_h = int((34 + 30 * len(sub_lines)) * s)
                sy1 = board_rect[3] - int(20 * s)
                sy0 = sy1 - sub_h
                sx0 = board_rect[0] + int(36 * s)
                sx1 = board_rect[2] - int(36 * s)
                draw.rounded_rectangle((sx0, sy0, sx1, sy1), radius=int(14 * s), fill=_hex(theme["sub_bg"]))
                line_gap = int(28 * s)
                start_y = (sy0 + sy1) // 2 - ((len(sub_lines) - 1) * line_gap) // 2
                for li, ln in enumerate(sub_lines):
                    _draw_centered_text(draw, ln, width // 2, start_y + li * line_gap, sub_font, _hex(theme["sub_ink"]))

            proc.stdin.write(img.tobytes())
    finally:
        proc.stdin.close()
    _, err = proc.communicate(timeout=180)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg scene encode failed: {(err or b'').decode('utf-8', errors='ignore')[-400:]}")


# ---------------------------------------------------------------------------
# FFmpeg Concat & Complete Builder
# ---------------------------------------------------------------------------
def build_whiteboard_video(
    lesson: dict[str, Any],
    out_mp4: Path,
    theme: str = "whiteboard",
    quality: str = "medium",
    voice: str = DEFAULT_VOICE,
    speed: float = 1.0,
    include_intro: bool = True,
    out_srt: Path | None = None,
    on_progress: Callable[[str, int, int, int, str], None] | None = None,
) -> dict[str, Any]:
    """Render a full whiteboard lesson MP4 + SRT subtitles using Pillow + Piper/FFmpeg + FFmpeg."""
    try:
        import PIL  # noqa: F401
    except ImportError as exc:
        raise RuntimeError("Pillow is not installed. Run: pip install pillow") from exc

    ffmpeg_exe = find_ffmpeg()
    if not ffmpeg_exe:
        raise RuntimeError("FFmpeg is not installed. Install FFmpeg or run: pip install imageio-ffmpeg")

    scenes = list(lesson.get("scenes") or [])
    if not scenes:
        raise RuntimeError("Lesson contains no scenes to render.")

    out_mp4 = Path(out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    if out_srt is None:
        out_srt = out_mp4.with_suffix(".srt")

    total = len(scenes)
    voice_engines_used: list[str] = []
    srt_entries: list[tuple[float, float, str]] = []
    cursor_time = 0.0

    def emit(stage: str, pct: int, cur_scene: int, msg: str) -> None:
        if on_progress:
            on_progress(stage, pct, cur_scene, total, msg)
        else:
            print(f"[{pct:3d}%] ({stage}) {msg}")

    with tempfile.TemporaryDirectory(prefix="sky_wb_") as tmp_str:
        tmp = Path(tmp_str)
        clip_paths: list[Path] = []

        if include_intro:
            emit("whiteboard", 6, 0, "Pillow drawing whiteboard intro title card…")
            intro_mp4 = tmp / "00_intro.mp4"
            intro_sec = 2.6
            render_intro_clip(lesson, ffmpeg_exe, intro_mp4, theme_name=theme, quality=quality, seconds=intro_sec)
            clip_paths.append(intro_mp4)
            cursor_time += intro_sec

        for idx, scene in enumerate(scenes):
            base_pct = 10 + int((idx / max(1, total)) * 75)
            say_text = str(scene.get("say") or "").strip()
            wav_path = tmp / f"voice_{idx}.wav"

            emit("voice", base_pct, idx + 1, f"Generating voiceover & subtitles (scene {idx + 1}/{total})…")
            audio_dur, v_engine = synthesize_voice(say_text, wav_path, ffmpeg_exe, voice=voice, speed=speed)
            voice_engines_used.append(v_engine)
            scene_sec = max(2.8, audio_dur + 0.6)
            srt_entries.append((cursor_time, cursor_time + scene_sec, say_text))
            cursor_time += scene_sec

            draw_pct = base_pct + int(36 / max(1, total))
            emit("whiteboard", draw_pct, idx + 1, f"Pillow drawing whiteboard animation (scene {idx + 1}/{total}, {v_engine}, {scene_sec:.1f}s)…")
            clip_mp4 = tmp / f"scene_{idx + 1:02d}.mp4"
            render_scene_clip(
                scene=scene,
                lesson_title=str(lesson.get("title") or "Lesson"),
                scene_idx=idx,
                scene_total=total,
                wav_path=wav_path,
                seconds=scene_sec,
                ffmpeg_exe=ffmpeg_exe,
                out_mp4=clip_mp4,
                theme_name=theme,
                quality=quality,
            )
            clip_paths.append(clip_mp4)

        # Write .srt subtitle file
        write_srt(srt_entries, out_srt)

        # Join all scene MP4s with FFmpeg concat demuxer
        emit("ffmpeg", 90, total, f"FFmpeg joining {len(clip_paths)} whiteboard scenes into final MP4…")
        concat_txt = tmp / "concat.txt"
        concat_txt.write_text(
            "\n".join(f"file '{p.as_posix()}'" for p in clip_paths),
            encoding="utf-8",
        )
        cmd = [
            ffmpeg_exe, "-y",
            "-f", "concat", "-safe", "0",
            "-i", str(concat_txt),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "fast", "-crf", "22",
            "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart",
            str(out_mp4),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
        if res.returncode != 0 or not out_mp4.exists():
            raise RuntimeError(f"FFmpeg concat failed: {(res.stderr or '')[-500:]}")

    primary_voice = voice_engines_used[0] if voice_engines_used else "silence"
    emit("done", 100, total, f"Done! Saved {out_mp4.name} + {out_srt.name} ({cursor_time:.1f}s, voice={primary_voice}).")
    return {
        "mp4": str(out_mp4),
        "srt": str(out_srt),
        "duration": round(cursor_time, 2),
        "voice_engine": primary_voice,
        "scenes": total,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Turn any student doubt into an animated whiteboard MP4.")
    parser.add_argument("doubt", nargs="*", help="Student question (leave empty to type interactively).")
    parser.add_argument("--demo", action="store_true", help="Render the built-in Binary Search whiteboard demo.")
    parser.add_argument("--out", default="whiteboard_lesson.mp4", help="Output MP4 file path.")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Ollama model name (default: llama3.2).")
    parser.add_argument("--voice", default=DEFAULT_VOICE, help="Piper voice model name or .onnx path.")
    parser.add_argument("--theme", choices=list(BOARD_THEMES.keys()), default="whiteboard", help="Board visual theme.")
    parser.add_argument("--quality", choices=list(QUALITY_PRESETS.keys()), default="medium", help="Output video quality.")
    parser.add_argument("--speed", type=float, default=1.0, help="Speech speed multiplier (0.7 to 1.4).")
    parser.add_argument("--no-intro", action="store_true", help="Skip the intro whiteboard title card.")
    args = parser.parse_args()

    if args.demo:
        lesson = DEMO_LESSON
    else:
        question = " ".join(args.doubt).strip()
        if not question:
            question = input("\nStudent doubt: ").strip()
        if not question:
            sys.exit("Please enter a doubt or run with --demo.")
        print(f"\nAsking Ollama teaching agent ({args.model})…")
        lesson = ask_lecturer(question, model=args.model)

    print(f"Lesson: {lesson.get('title')} ({len(lesson.get('scenes', []))} scenes)\n")
    result = build_whiteboard_video(
        lesson=lesson,
        out_mp4=Path(args.out),
        theme=args.theme,
        quality=args.quality,
        voice=args.voice,
        speed=args.speed,
        include_intro=not args.no_intro,
    )
    print(f"\nSaved MP4 : {result['mp4']}")
    print(f"Saved SRT : {result['srt']}")
    print(f"Voice used: {result['voice_engine']}")


if __name__ == "__main__":
    main()
