# Sky Studio — Whiteboard AI Video Creator

Turns any student doubt into a narrated, subtitled **Whiteboard MP4 video** — usable both directly from the terminal (`whiteboard.py`) and as a full local website (**Sky Studio**).

## Pipeline

| Step | What does it |
| --- | --- |
| **Student asks a doubt** | Question typed in the terminal (`python whiteboard.py`) or in the Sky Studio web UI |
| **Ollama + teaching agent** | Ollama with a university-lecturer prompt plans step-by-step whiteboard scenes (JSON) |
| **Whiteboard animation** | Python (**Pillow**) draws animated text, boxes, arrows, bars, marks, dry-erase grid, and formula notes |
| **Voice + subtitles** | **Piper** neural voice if installed, otherwise **FFmpeg's voice** (`flite`), then Windows Speech fallback; burns subtitles onto the board **and** saves an `.srt` file |
| **Final MP4** | **FFmpeg** encodes and joins every scene into a web-ready H.264/AAC MP4 (`+faststart`) |

## Quick Start

### 1. Install lightweight Whiteboard dependencies
```powershell
python -m pip install pillow imageio-ffmpeg
```
Or run the full setup script (also installs Piper TTS + `en_US-lessac-medium.onnx` voice model; pass `-WithManim` if you also want the optional Manim engine):
```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

### 2. Run in Terminal (`whiteboard.py`)
```powershell
python whiteboard.py --demo
python whiteboard.py "Explain binary search"
python whiteboard.py                              # asks for your doubt interactively
python whiteboard.py --theme chalkboard "How do clouds form?"
```
Outputs both `<name>.mp4` and `<name>.srt` subtitles.

### 3. Run the Website (`Sky Studio`)
```powershell
python app.py
```
Or double-click `start.bat` and open `http://127.0.0.1:8000`.

### 4. Enable live Ollama teaching agent
```powershell
ollama serve
ollama pull llama3.2
```

## Themes & Engines

- **Board Themes**: `whiteboard` (default dry-erase board with subtle dot grid & marker tray), `chalkboard`, `navy` (blueprint), and `sky`.
- **Engines in Web Studio**: **Whiteboard (Pillow + Piper/FFmpeg + FFmpeg)** is the default; **Manim (Manim + Piper + MoviePy + FFmpeg)** remains available as an optional switch.
