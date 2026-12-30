# Sky Studio Whiteboard Setup Script (Windows)
# Installs lightweight Whiteboard dependencies (Pillow + imageio-ffmpeg)
# and optionally installs Piper TTS + the en_US-lessac-medium voice model.

param(
    [switch]$WithPiper = $true,
    [switch]$WithManim = $false
)

$ErrorActionPreference = "Stop"

Write-Host "`n=== Sky Studio Whiteboard Setup ===" -ForegroundColor Cyan

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python not found on PATH. Install Python 3.11+ first."
}
Write-Host "Python: $(python --version)" -ForegroundColor Green

Write-Host "`nInstalling core Whiteboard packages (FastAPI, Uvicorn, Pillow, imageio-ffmpeg)..." -ForegroundColor Yellow
python -m pip install --upgrade fastapi uvicorn pydantic pillow imageio-ffmpeg

if ($WithPiper) {
    Write-Host "`nInstalling Piper TTS (optional neural voice — falls back to FFmpeg flite / Windows Speech if skipped)..." -ForegroundColor Yellow
    try {
        python -m pip install --upgrade piper-tts
        $voicesDir = Join-Path $PSScriptRoot "voices"
        New-Item -ItemType Directory -Force -Path $voicesDir | Out-Null

        $onnxPath = Join-Path $voicesDir "en_US-lessac-medium.onnx"
        $jsonPath = Join-Path $voicesDir "en_US-lessac-medium.onnx.json"
        $baseUrl = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium"

        if (-not (Test-Path $onnxPath)) {
            Write-Host "Downloading Piper voice model (en_US-lessac-medium.onnx)..." -ForegroundColor Yellow
            Invoke-WebRequest -Uri "$baseUrl/en_US-lessac-medium.onnx" -OutFile $onnxPath
        }
        if (-not (Test-Path $jsonPath)) {
            Invoke-WebRequest -Uri "$baseUrl/en_US-lessac-medium.onnx.json" -OutFile $jsonPath
        }
    } catch {
        Write-Host "Piper install skipped: $_ (FFmpeg/Windows Speech fallback still works!)" -ForegroundColor Magenta
    }
}

if ($WithManim) {
    Write-Host "`nInstalling optional Manim + MoviePy engine..." -ForegroundColor Yellow
    python -m pip install --upgrade manim moviepy
}

Write-Host "`nChecking Ollama..." -ForegroundColor Yellow
if (Get-Command ollama -ErrorAction SilentlyContinue) {
    Write-Host "Ollama found! Run:  ollama pull llama3.2" -ForegroundColor Green
} else {
    Write-Host "Ollama not on PATH. Install from https://ollama.com and run: ollama pull llama3.2" -ForegroundColor Magenta
}

Write-Host "`n=== Setup Complete ===" -ForegroundColor Cyan
Write-Host "Terminal mode :  python whiteboard.py --demo" -ForegroundColor Green
Write-Host "Web app mode  :  .\start.bat   (http://127.0.0.1:8000)`n" -ForegroundColor Green
