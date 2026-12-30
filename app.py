"""Sky Studio — FastAPI web server combining Ollama, Manim, Piper, MoviePy, and FFmpeg."""
from __future__ import annotations

import asyncio
import json
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from pipeline.checker import ROOT_DIR, get_system_status
from pipeline.db import Database
from pipeline.demo_lessons import DEMO_LESSONS, find_demo_lesson
from pipeline.ollama_client import generate_lesson, normalize_lesson
from pipeline.renderer import SUBS_DIR, THUMBS_DIR, VIDEOS_DIR, cancel_job, extract_thumbnail, probe_duration, start_render_job

DATA_DIR = ROOT_DIR / "data"
STATIC_DIR = ROOT_DIR / "static"
db = Database(DATA_DIR / "sky.db")


def _seed_demo_video() -> None:
    """Copy the existing binary_search_demo.mp4 into the Library on first run."""
    VIDEOS_DIR.mkdir(parents=True, exist_ok=True)
    THUMBS_DIR.mkdir(parents=True, exist_ok=True)
    if db.get_video("demo-binary-search"):
        return
    src = ROOT_DIR / "binary_search_demo.mp4"
    if not src.exists():
        return
    dst = VIDEOS_DIR / "binary_search_demo.mp4"
    if not dst.exists():
        shutil.copy2(src, dst)
    thumb_name = "demo-binary-search.jpg"
    thumb_ok = extract_thumbnail(dst, THUMBS_DIR / thumb_name, seek_sec=6.5)
    duration = probe_duration(dst) or 30.0
    db.add_video(
        {
            "id": "demo-binary-search",
            "title": DEMO_LESSONS["binary-search"]["title"],
            "topic": DEMO_LESSONS["binary-search"]["topic"],
            "summary": DEMO_LESSONS["binary-search"]["summary"],
            "filename": dst.name,
            "thumbnail": thumb_name if thumb_ok else None,
            "duration": duration,
            "size_bytes": dst.stat().st_size,
            "quality": "medium",
            "theme": "navy",
            "voice": "en_US-lessac-medium",
            "model": "demo",
            "source": "demo",
            "lesson": DEMO_LESSONS["binary-search"],
        }
    )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _seed_demo_video()
    yield


app = FastAPI(title="Sky Studio", version="1.0.0", lifespan=lifespan)

# Static mounts
STATIC_DIR.mkdir(parents=True, exist_ok=True)
VIDEOS_DIR.mkdir(parents=True, exist_ok=True)
THUMBS_DIR.mkdir(parents=True, exist_ok=True)
SUBS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.mount("/media/videos", StaticFiles(directory=str(VIDEOS_DIR)), name="videos")
app.mount("/media/thumbs", StaticFiles(directory=str(THUMBS_DIR)), name="thumbs")
app.mount("/media/subs", StaticFiles(directory=str(SUBS_DIR)), name="subs")


# --- Request models ---
class GenerateRequest(BaseModel):
    doubt: str = Field(..., min_length=1, max_length=2000)
    model: str = "llama3.2"
    allow_demo_fallback: bool = True


class RenderRequest(BaseModel):
    lesson: dict[str, Any]
    engine: str = "whiteboard"
    quality: str = "medium"
    theme: str = "whiteboard"
    voice: str = "en_US-lessac-medium"
    speed: float = 1.0
    include_intro: bool = True
    model: str = "demo"
    source: str = "pipeline"


class SaveChatRequest(BaseModel):
    id: str | None = None
    title: str = "New Chat"
    messages: list[dict[str, Any]] = Field(default_factory=list)


# --- Routes ---
@app.get("/")
def index():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/status")
def api_status():
    return get_system_status()


@app.get("/api/demos")
def api_demos():
    return {
        "demos": [
            {"id": key, **lesson}
            for key, lesson in DEMO_LESSONS.items()
        ]
    }


@app.post("/api/generate")
def api_generate(req: GenerateRequest):
    status = get_system_status()
    if status["ollama_ready"]:
        ollama_tool = next(t for t in status["tools"] if t["id"] == "ollama")
        model = req.model if req.model in ollama_tool["models"] else ollama_tool["models"][0]
        try:
            lesson = generate_lesson(req.doubt, model=model)
            return {
                "lesson": lesson,
                "model": model,
                "source": "ollama",
                "notice": None,
            }
        except Exception as exc:
            if not req.allow_demo_fallback:
                raise HTTPException(status_code=502, detail=str(exc)) from exc
            demo = find_demo_lesson(req.doubt)
            if demo:
                return {
                    "lesson": demo,
                    "model": "demo",
                    "source": "demo",
                    "notice": f"Ollama hit an error ({exc}). Loaded the matching built-in lesson instead.",
                }
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    demo = find_demo_lesson(req.doubt)
    if demo:
        return {
            "lesson": demo,
            "model": "demo",
            "source": "demo",
            "notice": "Ollama is offline — loaded a built-in interactive lesson. Start Ollama for any topic.",
        }

    raise HTTPException(
        status_code=503,
        detail=(
            "Ollama is not running yet, so custom doubts can't be generated live. "
            "Start Ollama and pull a model (ollama pull llama3.2), or try one of the built-in topics: "
            "Binary Search, Bubble Sort, How Clouds Form, or Stack vs Queue."
        ),
    )


@app.post("/api/render")
def api_render(req: RenderRequest):
    try:
        clean_lesson = normalize_lesson(req.lesson)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    options = {
        "engine": req.engine if req.engine in ("whiteboard", "manim") else "whiteboard",
        "quality": req.quality if req.quality in ("low", "medium", "high") else "medium",
        "theme": req.theme if req.theme in ("whiteboard", "chalkboard", "navy", "sky", "obsidian", "paper") else "whiteboard",
        "voice": req.voice,
        "speed": max(0.6, min(1.5, req.speed)),
        "include_intro": req.include_intro,
        "model": req.model,
        "source": req.source,
    }
    job = start_render_job(db, clean_lesson, options)
    return {"job": job}


@app.get("/api/jobs")
def api_jobs():
    return {"jobs": db.list_jobs()}


@app.get("/api/jobs/{job_id}")
def api_job(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return {"job": job}


@app.post("/api/jobs/{job_id}/cancel")
def api_job_cancel(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    cancelled = cancel_job(job_id)
    return {"cancelled": cancelled, "job": db.get_job(job_id)}


@app.get("/api/jobs/{job_id}/stream")
async def api_job_stream(job_id: str, request: Request):
    if not db.get_job(job_id):
        raise HTTPException(status_code=404, detail="Job not found.")

    async def event_gen():
        last_key = None
        while True:
            if await request.is_disconnected():
                break
            job = db.get_job(job_id)
            if not job:
                break
            payload = dict(job)
            if job.get("video_id"):
                payload["video"] = db.get_video(job["video_id"])
            key = (job["status"], job["stage"], job["progress"], len(job["logs"]), job["updated_at"])
            if key != last_key:
                last_key = key
                yield f"data: {json.dumps(payload)}\n\n"
            if job["status"] in ("completed", "failed", "cancelled"):
                break
            await asyncio.sleep(0.55)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/videos")
def api_videos():
    return {"videos": db.list_videos()}


@app.get("/api/videos/{video_id}")
def api_video(video_id: str):
    video = db.get_video(video_id)
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    return {"video": video}


@app.get("/api/videos/{video_id}/download")
def api_video_download(video_id: str):
    video = db.get_video(video_id)
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    path = VIDEOS_DIR / video["filename"]
    if not path.exists():
        raise HTTPException(status_code=404, detail="Video file missing on disk.")
    return FileResponse(str(path), media_type="video/mp4", filename=video["filename"])


@app.get("/api/videos/{video_id}/subtitles")
def api_video_subtitles(video_id: str):
    video = db.get_video(video_id)
    if not video or not video.get("srt_filename"):
        raise HTTPException(status_code=404, detail="Subtitles not available for this video.")
    path = SUBS_DIR / video["srt_filename"]
    if not path.exists():
        raise HTTPException(status_code=404, detail="Subtitle file missing on disk.")
    return FileResponse(str(path), media_type="application/x-subrip", filename=video["srt_filename"])


@app.delete("/api/videos/{video_id}")
def api_video_delete(video_id: str):
    video = db.delete_video(video_id)
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    vid_path = VIDEOS_DIR / video["filename"]
    if vid_path.exists():
        try:
            vid_path.unlink()
        except OSError:
            pass
    if video.get("thumbnail"):
        tname = Path(video["thumbnail"]).name
        tpath = THUMBS_DIR / tname
        if tpath.exists():
            try:
                tpath.unlink()
            except OSError:
                pass
    if video.get("srt_filename"):
        spath = SUBS_DIR / video["srt_filename"]
        if spath.exists():
            try:
                spath.unlink()
            except OSError:
                pass
    return {"deleted": True, "id": video_id}


@app.get("/api/chats")
def api_chats():
    return {"chats": db.list_chats()}


@app.get("/api/chats/{chat_id}")
def api_chat(chat_id: str):
    chat = db.get_chat(chat_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found.")
    return {"chat": chat}


@app.post("/api/chats")
def api_save_chat(req: SaveChatRequest):
    return {"chat": db.save_chat(req.id, req.title, req.messages)}


@app.delete("/api/chats/{chat_id}")
def api_delete_chat(chat_id: str):
    if not db.delete_chat(chat_id):
        raise HTTPException(status_code=404, detail="Chat not found.")
    return {"deleted": True}


if __name__ == "__main__":
    import uvicorn

    print("\n  Sky Studio is starting at http://127.0.0.1:8000\n")
    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=False)
