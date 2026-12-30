"""Live environment checker for Ollama, Pillow (Whiteboard), Piper, FFmpeg, Manim, and MoviePy."""
from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

from whiteboard import ffmpeg_has_flite

ROOT_DIR = Path(__file__).resolve().parent.parent
VOICES_DIR = ROOT_DIR / "voices"
OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")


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


def _pkg_version(dist_name: str, module_name: str) -> tuple[bool, str | None]:
    spec = importlib.util.find_spec(module_name)
    if spec is None:
        return False, None
    try:
        return True, importlib.metadata.version(dist_name)
    except importlib.metadata.PackageNotFoundError:
        return True, "installed"


def check_ollama() -> dict[str, Any]:
    binary = shutil.which("ollama")
    if not binary and os.name == "nt":
        win_path = Path.home() / "AppData" / "Local" / "Programs" / "Ollama" / "ollama.exe"
        if win_path.exists():
            binary = str(win_path)

    models: list[str] = []
    running = False
    error = None
    try:
        req = urllib.request.Request(f"{OLLAMA_HOST}/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            models = [m.get("name", "") for m in payload.get("models", []) if m.get("name")]
            running = True
    except Exception as exc:
        error = str(exc)

    if running and models:
        status = "ready"
        detail = f"Running ({len(models)} model{'s' if len(models) != 1 else ''}) — lecturer teaching agent active"
    elif running:
        status = "partial"
        detail = "Running, but no models pulled. Run: ollama pull llama3.2"
    elif binary:
        status = "partial"
        detail = "Installed, but server is not running. Start Ollama to enable AI teaching agent."
    else:
        status = "missing"
        detail = "Not installed. Install from ollama.com and pull llama3.2."

    return {
        "id": "ollama",
        "name": "Ollama",
        "role": "Teaching Agent (Lecturer)",
        "status": status,
        "installed": bool(binary or running),
        "running": running,
        "models": models,
        "path": binary,
        "host": OLLAMA_HOST,
        "detail": detail,
        "error": error if not running else None,
        "install_cmd": "ollama pull llama3.2",
    }


def check_pillow() -> dict[str, Any]:
    installed, version = _pkg_version("pillow", "PIL")
    return {
        "id": "pillow",
        "name": "Pillow",
        "role": "Whiteboard Animation",
        "status": "ready" if installed else "missing",
        "installed": installed,
        "version": version,
        "detail": f"Pillow {version} ready — draws whiteboard text, boxes & marks" if installed else "Install with: pip install pillow",
        "install_cmd": "pip install pillow",
    }


def check_piper(ffmpeg_exe: str | None = None) -> dict[str, Any]:
    mod_ok, version = _pkg_version("piper-tts", "piper")
    cli = shutil.which("piper")
    voices = find_piper_voices()
    has_flite = ffmpeg_has_flite(ffmpeg_exe)
    has_sapi = os.name == "nt"
    installed = bool(mod_ok or cli)

    if installed and voices:
        status = "ready"
        detail = f"Ready ({len(voices)} neural voice model{'s' if len(voices) != 1 else ''})"
    elif has_flite:
        status = "partial"
        detail = "Piper missing — FFmpeg flite voice will be used automatically."
    elif has_sapi:
        status = "partial"
        detail = "Piper optional — Windows speech fallback active until a .onnx voice is added."
    elif installed:
        status = "partial"
        detail = "Piper installed, waiting for .onnx voice model in voices/"
    else:
        status = "missing"
        detail = "Install with: pip install piper-tts (plus en_US-lessac-medium.onnx)"

    return {
        "id": "piper",
        "name": "Piper / Voice",
        "role": "Voice + Subtitles (.srt)",
        "status": status,
        "installed": installed,
        "version": version,
        "path": cli,
        "voices": voices,
        "has_flite": has_flite,
        "has_sapi": has_sapi,
        "detail": detail,
        "install_cmd": "pip install piper-tts",
    }


def check_ffmpeg() -> dict[str, Any]:
    exe = find_ffmpeg()
    probe = find_ffprobe()
    has_flite = ffmpeg_has_flite(exe) if exe else False
    version = None
    if exe:
        try:
            res = subprocess.run([exe, "-version"], capture_output=True, text=True, timeout=4)
            if res.returncode == 0 and res.stdout:
                first_line = res.stdout.splitlines()[0]
                parts = first_line.split()
                version = parts[2] if len(parts) >= 3 else first_line[:24]
        except Exception:
            version = "detected"
    voice_note = " (with flite voice)" if has_flite else ""
    return {
        "id": "ffmpeg",
        "name": "FFmpeg",
        "role": "Final MP4 Encoding",
        "status": "ready" if exe else "missing",
        "installed": bool(exe),
        "version": version,
        "has_flite": has_flite,
        "path": exe,
        "ffprobe": probe,
        "detail": f"FFmpeg {version} ready{voice_note}" if exe else "Install FFmpeg or: pip install imageio-ffmpeg",
        "install_cmd": "pip install imageio-ffmpeg",
    }


def check_manim() -> dict[str, Any]:
    installed, version = _pkg_version("manim", "manim")
    return {
        "id": "manim",
        "name": "Manim (optional)",
        "role": "Alternative Engine",
        "status": "ready" if installed else "missing",
        "installed": installed,
        "version": version,
        "detail": f"Manim {version} ready" if installed else "Optional — Whiteboard mode uses Pillow instead",
        "install_cmd": "pip install manim",
    }


def check_moviepy() -> dict[str, Any]:
    installed, version = _pkg_version("moviepy", "moviepy")
    return {
        "id": "moviepy",
        "name": "MoviePy (optional)",
        "role": "Alternative Engine",
        "status": "ready" if installed else "missing",
        "installed": installed,
        "version": version,
        "detail": f"MoviePy {version} ready" if installed else "Optional — Whiteboard mode uses FFmpeg directly",
        "install_cmd": "pip install moviepy",
    }


def get_system_status() -> dict[str, Any]:
    ffmpeg = check_ffmpeg()
    tools = [
        check_ollama(),
        check_pillow(),
        check_piper(ffmpeg.get("path")),
        ffmpeg,
        check_manim(),
        check_moviepy(),
    ]
    by_id = {t["id"]: t for t in tools}
    whiteboard_ready = by_id["pillow"]["installed"] and by_id["ffmpeg"]["installed"]
    manim_ready = all(by_id[k]["installed"] for k in ("manim", "moviepy", "ffmpeg"))
    return {
        "python": sys.version.split()[0],
        "python_executable": sys.executable,
        "tools": tools,
        "whiteboard_ready": whiteboard_ready,
        "manim_ready": manim_ready,
        "render_ready": whiteboard_ready or manim_ready,
        "full_ready": whiteboard_ready and by_id["ollama"]["status"] == "ready",
        "ollama_ready": by_id["ollama"]["status"] == "ready",
        "default_engine": "whiteboard",
        "default_voice": (by_id["piper"]["voices"][0]["name"] if by_id["piper"].get("voices") else "en_US-lessac-medium"),
    }
