"""Full 5-tool video rendering orchestrator: Piper -> Manim -> MoviePy -> FFmpeg."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import wave
from pathlib import Path
from typing import Any

from .checker import ROOT_DIR, find_ffmpeg, find_ffprobe, find_piper_voices, get_system_status
from .db import Database
from whiteboard import build_whiteboard_video

VIDEOS_DIR = ROOT_DIR / "outputs" / "videos"
THUMBS_DIR = ROOT_DIR / "outputs" / "thumbs"
SUBS_DIR = ROOT_DIR / "outputs" / "subs"
MANIM_SCRIPT = Path(__file__).resolve().parent / "manim_scene.py"

QUALITY_FLAGS = {
    "low": "-ql",      # 480p15 (fast preview)
    "medium": "-qm",   # 720p30
    "high": "-qh",     # 1080p60
}

_CANCEL_FLAGS: dict[str, threading.Event] = {}


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return (slug[:42] or "lesson")


def probe_duration(video_path: Path) -> float:
    ffprobe = find_ffprobe()
    if ffprobe:
        try:
            res = subprocess.run(
                [
                    ffprobe,
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    str(video_path),
                ],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if res.returncode == 0 and res.stdout.strip():
                return round(float(res.stdout.strip()), 2)
        except Exception:
            pass
    ffmpeg = find_ffmpeg()
    if ffmpeg:
        try:
            res = subprocess.run([ffmpeg, "-i", str(video_path)], capture_output=True, text=True, timeout=10)
            match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr or "")
            if match:
                h, m, s = int(match.group(1)), int(match.group(2)), float(match.group(3))
                return round(h * 3600 + m * 60 + s, 2)
        except Exception:
            pass
    return 0.0


def extract_thumbnail(video_path: Path, thumb_path: Path, seek_sec: float = 2.0) -> bool:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return False
    thumb_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-y",
        "-ss",
        str(max(0.1, seek_sec)),
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-q:v",
        "3",
        str(thumb_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    return res.returncode == 0 and thumb_path.exists()


def _resolve_voice_arg(voice: str) -> str:
    voices = find_piper_voices()
    for v in voices:
        if v["name"] == voice or v["path"] == voice:
            return v["path"]
    return voice


def _synthesize_piper(text: str, out_wav: Path, voice: str, speed: float = 1.0) -> None:
    piper_cli = shutil.which("piper")
    model_arg = _resolve_voice_arg(voice)
    length_scale = max(0.65, min(1.5, 1.0 / max(0.5, speed)))
    base_cmd = [piper_cli] if piper_cli else [sys.executable, "-m", "piper"]
    cmd = [
        *base_cmd,
        "-m",
        model_arg,
        "--length_scale",
        f"{length_scale:.2f}",
        "-f",
        str(out_wav),
    ]
    res = subprocess.run(
        cmd,
        input=text,
        capture_output=True,
        text=True,
        timeout=90,
    )
    if res.returncode != 0 or not out_wav.exists():
        # Retry with original positional syntax from doubt_video.py for older piper versions
        cmd_alt = [*base_cmd, "-m", model_arg, "-f", str(out_wav), "--", text]
        res2 = subprocess.run(cmd_alt, capture_output=True, text=True, timeout=90)
        if res2.returncode != 0 or not out_wav.exists():
            err = (res.stderr or res2.stderr or res.stdout or "Piper failed").strip()
            raise RuntimeError(f"Piper voice synthesis failed: {err[:400]}")


def _write_silence_wav(out_wav: Path, seconds: float = 3.0, rate: int = 22050) -> None:
    nframes = max(1, int(seconds * rate))
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"\x00\x00" * nframes)


def _wav_duration(wav_path: Path) -> float:
    with wave.open(str(wav_path), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate() or 22050)


def _load_moviepy():
    """Support both MoviePy 2.x and 1.x APIs cleanly."""
    try:
        from moviepy import AudioFileClip, VideoFileClip, concatenate_videoclips  # type: ignore

        return VideoFileClip, AudioFileClip, concatenate_videoclips, 2
    except ImportError:
        from moviepy.editor import AudioFileClip, VideoFileClip, concatenate_videoclips  # type: ignore

        return VideoFileClip, AudioFileClip, concatenate_videoclips, 1


def _attach_audio(clip, audio, major: int):
    return clip.with_audio(audio) if major == 2 else clip.set_audio(audio)


def _cancel_check(cancel_event: threading.Event) -> None:
    if cancel_event.is_set():
        raise InterruptedError("Render cancelled by user.")


def cancel_job(jid: str) -> bool:
    ev = _CANCEL_FLAGS.get(jid)
    if ev:
        ev.set()
        return True
    return False


def start_render_job(db: Database, lesson: dict[str, Any], options: dict[str, Any]) -> dict[str, Any]:
    job = db.create_job(lesson.get("title") or "Sky Lesson", lesson, options)
    jid = job["id"]
    cancel_event = threading.Event()
    _CANCEL_FLAGS[jid] = cancel_event
    thread = threading.Thread(target=_run_pipeline, args=(db, jid, lesson, options, cancel_event), daemon=True)
    thread.start()
    return job


def _run_pipeline(
    db: Database,
    jid: str,
    lesson: dict[str, Any],
    options: dict[str, Any],
    cancel_event: threading.Event,
) -> None:
    VIDEOS_DIR.mkdir(parents=True, exist_ok=True)
    THUMBS_DIR.mkdir(parents=True, exist_ok=True)
    SUBS_DIR.mkdir(parents=True, exist_ok=True)

    engine = str(options.get("engine") or "whiteboard").lower()
    if engine == "whiteboard":
        _run_whiteboard_pipeline(db, jid, lesson, options, cancel_event)
        return

    quality = str(options.get("quality") or "medium").lower()
    qflag = QUALITY_FLAGS.get(quality, "-qm")
    theme = str(options.get("theme") or "navy").lower()
    voice = str(options.get("voice") or "en_US-lessac-medium")
    speed = float(options.get("speed") or 1.0)
    include_intro = bool(options.get("include_intro", True))
    model = str(options.get("model") or "demo")
    source = str(options.get("source") or "pipeline")
    scenes = list(lesson.get("scenes") or [])

    try:
        status = get_system_status()
        by_id = {t["id"]: t for t in status["tools"]}
        missing = [t["name"] for t in status["tools"] if t["id"] in ("manim", "moviepy", "ffmpeg") and not t["installed"]]
        if missing:
            raise RuntimeError(
                f"Missing required rendering tool(s): {', '.join(missing)}. "
                "Open Pipeline Status or run setup.ps1 to install them."
            )

        piper_available = by_id["piper"]["installed"] and bool(by_id["piper"].get("voices") or Path(voice).exists())
        ffmpeg_exe = find_ffmpeg()
        if ffmpeg_exe:
            os.environ["IMAGEIO_FFMPEG_EXE"] = ffmpeg_exe

        VideoFileClip, AudioFileClip, concatenate_videoclips, mp_major = _load_moviepy()
        total = len(scenes)
        if total == 0:
            raise RuntimeError("Lesson contains no scenes to render.")

        db.update_job(
            jid,
            status="running",
            stage="prepare",
            progress=4,
            message="Preparing render workspace…",
            log=f"Starting 5-tool render: '{lesson.get('title')}' ({total} scenes, {quality} quality, theme={theme}).",
        )

        with tempfile.TemporaryDirectory(prefix="sky_render_") as tmp_str:
            tmp = Path(tmp_str)
            opened_clips = []
            opened_audios = []
            rendered_paths: list[tuple[Path, Path | None]] = []

            try:
                # Optional Manim intro title card
                if include_intro:
                    _cancel_check(cancel_event)
                    db.update_job(
                        jid,
                        stage="manim",
                        progress=8,
                        message="Rendering Manim intro title card…",
                        log="Manim: rendering SkyIntroScene title card.",
                    )
                    intro_dir = tmp / "intro"
                    intro_env = {
                        **os.environ,
                        "SKY_SCENE": json.dumps(
                            {
                                "title": lesson.get("title", "Sky Lesson"),
                                "topic": lesson.get("topic", "Sky Studio"),
                                "summary": lesson.get("summary", ""),
                                "theme": theme,
                            }
                        ),
                    }
                    res = subprocess.run(
                        [
                            sys.executable,
                            "-m",
                            "manim",
                            qflag,
                            "--disable_caching",
                            "--media_dir",
                            str(intro_dir),
                            "-o",
                            "intro",
                            str(MANIM_SCRIPT),
                            "SkyIntroScene",
                        ],
                        env=intro_env,
                        capture_output=True,
                        text=True,
                        timeout=180,
                    )
                    if res.returncode == 0:
                        intro_mp4 = next(intro_dir.rglob("intro.mp4"), None)
                        if intro_mp4:
                            intro_wav = tmp / "intro_silence.wav"
                            _write_silence_wav(intro_wav, seconds=3.0)
                            rendered_paths.append((intro_mp4, intro_wav))
                    else:
                        db.update_job(jid, log=f"Intro skipped (Manim returned {res.returncode}).")

                # Per-scene Piper + Manim loop
                for idx, scene in enumerate(scenes):
                    _cancel_check(cancel_event)
                    base_pct = 12 + int((idx / max(1, total)) * 66)
                    wav_path = tmp / f"scene_{idx}.wav"

                    if piper_available:
                        db.update_job(
                            jid,
                            stage="piper",
                            progress=base_pct,
                            current_scene=idx + 1,
                            message=f"Piper synthesizing voiceover (scene {idx + 1}/{total})…",
                            log=f"Piper: generating WAV narration for scene {idx + 1} with voice '{voice}'.",
                        )
                        try:
                            _synthesize_piper(scene["say"], wav_path, voice, speed=speed)
                            dur = _wav_duration(wav_path) + 0.65
                        except Exception as piper_err:
                            dur = max(3.5, len(scene["say"].split()) / 2.3 + 1.0)
                            _write_silence_wav(wav_path, seconds=dur)
                            db.update_job(jid, log=f"Piper fallback to silence for scene {idx + 1}: {piper_err}")
                    else:
                        dur = max(3.5, len(scene["say"].split()) / 2.3 + 1.0)
                        _write_silence_wav(wav_path, seconds=dur)
                        db.update_job(
                            jid,
                            stage="piper",
                            progress=base_pct,
                            current_scene=idx + 1,
                            message=f"Piper voice model missing; timing silent scene {idx + 1}/{total}…",
                            log=f"Piper: no voice model found; using estimated {dur:.1f}s narration timing.",
                        )

                    _cancel_check(cancel_event)
                    manim_pct = base_pct + int(33 / max(1, total))
                    db.update_job(
                        jid,
                        stage="manim",
                        progress=manim_pct,
                        current_scene=idx + 1,
                        message=f"Manim animating scene {idx + 1}/{total}…",
                        log=f"Manim: rendering scene {idx + 1} (layout={scene.get('layout', 'array')}, {dur:.1f}s).",
                    )
                    m_dir = tmp / f"m_{idx}"
                    scene_payload = {
                        **scene,
                        "title": lesson.get("title", "Lesson"),
                        "theme": theme,
                        "seconds": dur,
                        "scene_index": idx,
                        "scene_total": total,
                    }
                    env = {**os.environ, "SKY_SCENE": json.dumps(scene_payload)}
                    res = subprocess.run(
                        [
                            sys.executable,
                            "-m",
                            "manim",
                            qflag,
                            "--disable_caching",
                            "--media_dir",
                            str(m_dir),
                            "-o",
                            "clip",
                            str(MANIM_SCRIPT),
                            "SkyLessonScene",
                        ],
                        env=env,
                        capture_output=True,
                        text=True,
                        timeout=300,
                    )
                    if res.returncode != 0:
                        err_tail = (res.stderr or res.stdout or "").strip()[-500:]
                        raise RuntimeError(f"Manim failed on scene {idx + 1}: {err_tail}")
                    clip_mp4 = next(m_dir.rglob("clip.mp4"), None)
                    if not clip_mp4:
                        raise RuntimeError(f"Manim did not produce clip.mp4 for scene {idx + 1}.")
                    rendered_paths.append((clip_mp4, wav_path))

                # MoviePy composition
                _cancel_check(cancel_event)
                db.update_job(
                    jid,
                    stage="moviepy",
                    progress=82,
                    message="MoviePy editing & stitching clips with audio…",
                    log=f"MoviePy (v{mp_major}.x API): combining {len(rendered_paths)} clips and audio tracks.",
                )
                for mp4_path, wav_p in rendered_paths:
                    vclip = VideoFileClip(str(mp4_path))
                    if wav_p and wav_p.exists():
                        aclip = AudioFileClip(str(wav_p))
                        vclip = _attach_audio(vclip, aclip, mp_major)
                        opened_audios.append(aclip)
                    opened_clips.append(vclip)

                raw_out = tmp / "moviepy_raw.mp4"
                final_clip = concatenate_videoclips(opened_clips, method="compose")
                final_clip.write_videofile(
                    str(raw_out),
                    codec="libx264",
                    audio_codec="aac",
                    fps=30 if quality != "low" else 15,
                    logger=None,
                )
                final_clip.close()

                # FFmpeg web optimization + faststart + thumbnail
                _cancel_check(cancel_event)
                db.update_job(
                    jid,
                    stage="ffmpeg",
                    progress=93,
                    message="FFmpeg optimizing MP4 for web streaming & creating thumbnail…",
                    log="FFmpeg: remuxing H.264/AAC with yuv420p and +faststart.",
                )
                vid_id = uuid.uuid4().hex[:12]
                out_name = f"{_slugify(lesson.get('title', 'lesson'))}-{vid_id[:6]}.mp4"
                final_path = VIDEOS_DIR / out_name
                thumb_name = f"{vid_id[:8]}.jpg"
                thumb_path = THUMBS_DIR / thumb_name

                if ffmpeg_exe:
                    ff_cmd = [
                        ffmpeg_exe,
                        "-y",
                        "-i",
                        str(raw_out),
                        "-c:v",
                        "libx264",
                        "-pix_fmt",
                        "yuv420p",
                        "-preset",
                        "fast",
                        "-crf",
                        "22",
                        "-c:a",
                        "aac",
                        "-b:a",
                        "128k",
                        "-movflags",
                        "+faststart",
                        str(final_path),
                    ]
                    ff_res = subprocess.run(ff_cmd, capture_output=True, text=True, timeout=240)
                    if ff_res.returncode != 0:
                        shutil.copy2(raw_out, final_path)
                        db.update_job(jid, log="FFmpeg faststart pass failed; kept MoviePy output.")
                else:
                    shutil.copy2(raw_out, final_path)

                duration = probe_duration(final_path)
                thumb_ok = extract_thumbnail(final_path, thumb_path, seek_sec=min(4.0, max(1.0, duration * 0.25)))
                size_bytes = final_path.stat().st_size

                video = db.add_video(
                    {
                        "id": vid_id,
                        "title": lesson.get("title", "Sky Lesson"),
                        "topic": lesson.get("topic", "General"),
                        "summary": lesson.get("summary", ""),
                        "filename": out_name,
                        "thumbnail": thumb_name if thumb_ok else None,
                        "duration": duration,
                        "size_bytes": size_bytes,
                        "quality": quality,
                        "theme": theme,
                        "voice": voice if piper_available else "silent (no voice model)",
                        "model": model,
                        "source": source,
                        "lesson": lesson,
                    }
                )

                db.update_job(
                    jid,
                    status="completed",
                    stage="done",
                    progress=100,
                    video_id=video["id"],
                    message="Video rendered and saved to Library!",
                    log=f"Complete! Saved {out_name} ({duration:.1f}s, {size_bytes // 1024} KB).",
                )
            finally:
                for c in opened_clips:
                    try:
                        c.close()
                    except Exception:
                        pass
                for a in opened_audios:
                    try:
                        a.close()
                    except Exception:
                        pass
    except InterruptedError as exc:
        db.update_job(jid, status="cancelled", stage="cancelled", message=str(exc), error=str(exc), log=str(exc))
    except Exception as exc:
        db.update_job(
            jid,
            status="failed",
            stage="error",
            message=f"Render failed: {exc}",
            error=str(exc),
            log=f"ERROR: {exc}",
        )
    finally:
        _CANCEL_FLAGS.pop(jid, None)


def _run_whiteboard_pipeline(
    db: Database,
    jid: str,
    lesson: dict[str, Any],
    options: dict[str, Any],
    cancel_event: threading.Event,
) -> None:
    quality = str(options.get("quality") or "medium").lower()
    theme = str(options.get("theme") or "whiteboard").lower()
    if theme == "obsidian":
        theme = "navy"
    elif theme == "paper":
        theme = "whiteboard"
    voice = str(options.get("voice") or "en_US-lessac-medium")
    speed = float(options.get("speed") or 1.0)
    include_intro = bool(options.get("include_intro", True))
    model = str(options.get("model") or "demo")
    source = str(options.get("source") or "pipeline")

    try:
        vid_id = uuid.uuid4().hex[:12]
        slug = _slugify(lesson.get("title", "whiteboard-lesson"))
        out_name = f"{slug}-{vid_id[:6]}.mp4"
        srt_name = f"{slug}-{vid_id[:6]}.srt"
        thumb_name = f"{vid_id[:8]}.jpg"
        final_path = VIDEOS_DIR / out_name
        srt_path = SUBS_DIR / srt_name
        thumb_path = THUMBS_DIR / thumb_name

        db.update_job(
            jid,
            status="running",
            stage="prepare",
            progress=3,
            message="Starting Whiteboard engine (Pillow + Piper/FFmpeg + FFmpeg)…",
            log=f"Whiteboard render: '{lesson.get('title')}' (theme={theme}, quality={quality}).",
        )

        def on_progress(stage: str, pct: int, cur: int, total: int, msg: str) -> None:
            _cancel_check(cancel_event)
            mapped_stage = {
                "voice": "voice",
                "whiteboard": "whiteboard",
                "ffmpeg": "ffmpeg",
                "done": "ffmpeg",
            }.get(stage, stage)
            db.update_job(
                jid,
                stage=mapped_stage,
                progress=pct,
                current_scene=cur,
                total_scenes=total,
                message=msg,
                log=msg,
            )

        res = build_whiteboard_video(
            lesson=lesson,
            out_mp4=final_path,
            theme=theme,
            quality=quality,
            voice=voice,
            speed=speed,
            include_intro=include_intro,
            out_srt=srt_path,
            on_progress=on_progress,
        )

        duration = probe_duration(final_path) or float(res.get("duration") or 0)
        thumb_ok = extract_thumbnail(final_path, thumb_path, seek_sec=min(4.0, max(1.0, duration * 0.3)))
        size_bytes = final_path.stat().st_size

        video = db.add_video(
            {
                "id": vid_id,
                "title": lesson.get("title", "Whiteboard Lesson"),
                "topic": lesson.get("topic", "General"),
                "summary": lesson.get("summary", ""),
                "filename": out_name,
                "srt_filename": srt_name if srt_path.exists() else None,
                "thumbnail": thumb_name if thumb_ok else None,
                "duration": duration,
                "size_bytes": size_bytes,
                "quality": quality,
                "theme": theme,
                "voice": res.get("voice_engine") or voice,
                "model": model,
                "source": source,
                "engine": "whiteboard",
                "lesson": lesson,
            }
        )

        db.update_job(
            jid,
            status="completed",
            stage="done",
            progress=100,
            video_id=video["id"],
            message="Whiteboard MP4 + subtitles saved to Library!",
            log=f"Complete! {out_name} + {srt_name} ({duration:.1f}s, {size_bytes // 1024} KB, voice={res.get('voice_engine')}).",
        )
    except InterruptedError as exc:
        db.update_job(jid, status="cancelled", stage="cancelled", message=str(exc), error=str(exc), log=str(exc))
    except Exception as exc:
        db.update_job(
            jid,
            status="failed",
            stage="error",
            message=f"Whiteboard render failed: {exc}",
            error=str(exc),
            log=f"ERROR: {exc}",
        )
    finally:
        _CANCEL_FLAGS.pop(jid, None)
