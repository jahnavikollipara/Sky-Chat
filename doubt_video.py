"""Doubt -> Ollama (script) -> Piper (voice) -> Manim (animation) -> MoviePy/FFmpeg (MP4)
Usage: python doubt_video.py "Explain binary search"   |   python doubt_video.py --demo"""
import json, os, subprocess, sys, tempfile, urllib.request, wave
from pathlib import Path

MODEL, VOICE = "llama3.2", "en_US-lessac-medium"

try:  # Manim imports this file again to draw one scene
    from manim import *
    class Lesson(Scene):
        def construct(self):
            c = json.loads(os.environ["SCENE"])
            self.camera.background_color = "#10264a"
            self.add(Text(c["title"], font_size=36).to_edge(UP))
            boxes = VGroup()
            lo, hi = c.get("active") or [0, 99]
            for i, v in enumerate(c.get("items", [])):
                mark = c.get("marks", {}).get(str(i))
                sq = RoundedRectangle(width=1.1, height=1, corner_radius=.15)
                sq.set_fill("#0071e3", opacity=1 if mark else 0)
                label = Text(str(v), font_size=30).scale_to_fit_width(min(.9, .25 * len(str(v))))
                cell = VGroup(sq, label)
                if mark:
                    cell.add(Text(mark, font_size=22).next_to(sq, DOWN))
                if not lo <= i <= hi:
                    cell.set_opacity(.25)
                boxes.add(cell)
            if boxes:
                boxes.arrange(RIGHT, buff=.15, aligned_edge=UP)
                if boxes.width > 13:
                    boxes.scale_to_fit_width(13)
            words = c["say"].split()
            caption = "\n".join(" ".join(words[i:i + 10]) for i in range(0, len(words), 10))
            self.play(FadeIn(boxes, shift=UP * .3), FadeIn(Text(caption, font_size=26).to_edge(DOWN)), run_time=1)
            self.wait(max(.5, c["seconds"] - 1))
except ImportError:
    pass

def ask_ollama(doubt):
    prompt = ('Explain this doubt as a short visual lesson. Reply only with JSON: {"title":str,"scenes":'
              '[{"say":"1-2 simple sentences","items":[max 10 short labels],"active":[first,last],'
              '"marks":{"index":"label"}}]}. Use 4-7 scenes and trace one small example, checking every value. Doubt: ')
    body = json.dumps({"model": MODEL, "prompt": prompt + doubt, "format": "json", "stream": False}).encode()
    with urllib.request.urlopen("http://localhost:11434/api/generate", body) as r:
        return json.loads(json.load(r)["response"])

A = [3, 7, 11, 15, 19, 23, 31, 38, 42]
DEMO = {"title": "Binary search: find 38", "scenes": [
    {"say": "Binary search finds a value in a sorted list. Let us look for 38.", "items": A},
    {"say": "Low is the first position, high is the last, mid is halfway. The middle value is 19.", "items": A, "marks": {"0": "low", "4": "mid", "8": "high"}},
    {"say": "38 is bigger than 19, so drop the left half. The new middle value is 23 plus one step: 31.", "items": A, "active": [5, 8], "marks": {"5": "low", "6": "mid", "8": "high"}},
    {"say": "38 is bigger than 31, so move right again. The middle value is 38. Found it!", "items": A, "active": [7, 8], "marks": {"7": "mid", "8": "high"}},
    {"say": "Each step halves the search space, so binary search takes O(log n) time.", "items": A, "active": [7, 7], "marks": {"7": "found"}}]}
DEMO["scenes"][2]["say"] = "38 is bigger than 19, so drop the left half. The new middle value is 31."

def make(lesson, out="lesson.mp4"):
    from moviepy import VideoFileClip, AudioFileClip, concatenate_videoclips
    with tempfile.TemporaryDirectory() as tmp:
        clips = []
        for n, scene in enumerate(lesson["scenes"]):
            wav = f"{tmp}/{n}.wav"
            subprocess.run([sys.executable, "-m", "piper", "-m", VOICE, "-f", wav, "--", scene["say"]], check=True)
            with wave.open(wav) as w:
                scene["seconds"] = w.getnframes() / w.getframerate() + .6
            env = {**os.environ, "SCENE": json.dumps({**scene, "title": lesson["title"]})}
            subprocess.run([sys.executable, "-m", "manim", "-qm", "--media_dir", f"{tmp}/m{n}",
                            "-o", "clip", __file__, "Lesson"], env=env, check=True)
            video = VideoFileClip(str(next(Path(f"{tmp}/m{n}").rglob("clip.mp4"))))
            clips.append(video.with_audio(AudioFileClip(wav)))
        concatenate_videoclips(clips, method="compose").write_videofile(out, codec="libx264", audio_codec="aac")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    make(DEMO if sys.argv[1] == "--demo" else ask_ollama(" ".join(sys.argv[1:])))
