"""Manim scene renderer invoked per scene by pipeline/renderer.py.

Reads JSON scene payload from the SKY_SCENE environment variable.
Supports layouts: array, flow, bars, concept.
Supports themes: navy, sky, obsidian, paper.
"""
from __future__ import annotations

import json
import os
import textwrap

from manim import *  # noqa: F403

THEMES = {
    "navy": {
        "bg": "#10264a",
        "ink": "#f4f8ff",
        "soft": "#b8c9e6",
        "accent": "#0071e3",
        "accent_soft": "#2e8bff",
        "card": "#173463",
        "border": "#6085bf",
        "pill": "#0a1a35",
    },
    "sky": {
        "bg": "#16467e",
        "ink": "#ffffff",
        "soft": "#d4e6fb",
        "accent": "#38bdf8",
        "accent_soft": "#0ea5e9",
        "card": "#1d5596",
        "border": "#7cb8f0",
        "pill": "#0f335c",
    },
    "obsidian": {
        "bg": "#0b1120",
        "ink": "#f8fafc",
        "soft": "#94a3b8",
        "accent": "#3b82f6",
        "accent_soft": "#60a5fa",
        "card": "#172033",
        "border": "#475569",
        "pill": "#020617",
    },
    "paper": {
        "bg": "#f3f6fb",
        "ink": "#14213d",
        "soft": "#475569",
        "accent": "#0071e3",
        "accent_soft": "#2563eb",
        "card": "#ffffff",
        "border": "#cbd5e1",
        "pill": "#e2e8f0",
    },
}


def _safe_text(text: str, font_size: int, color: str, weight: str = NORMAL, max_width: float | None = None):
    mob = Text(str(text), font_size=font_size, color=color, weight=weight)
    if max_width and mob.width > max_width:
        mob.scale_to_fit_width(max_width)
    return mob


class SkyLessonScene(Scene):
    def construct(self):
        data = json.loads(os.environ["SKY_SCENE"])
        theme = THEMES.get(data.get("theme", "navy"), THEMES["navy"])
        self.camera.background_color = theme["bg"]

        title_text = str(data.get("title") or "Lesson")
        say_text = str(data.get("say") or "")
        layout = str(data.get("layout") or "array").lower()
        items = list(data.get("items") or [])
        active = data.get("active")
        lo, hi = (int(active[0]), int(active[1])) if isinstance(active, (list, tuple)) and len(active) == 2 else (0, len(items))
        marks = data.get("marks") or {}
        formula = str(data.get("formula") or "").strip()
        scene_idx = int(data.get("scene_index") or 0)
        scene_total = max(1, int(data.get("scene_total") or 1))
        seconds = float(data.get("seconds") or 4.0)

        # Header & progress dots
        title = _safe_text(title_text, font_size=34, color=theme["ink"], weight=BOLD, max_width=11.5)
        title.to_edge(UP, buff=0.45)

        dots = VGroup()
        for k in range(scene_total):
            dot = RoundedRectangle(
                width=0.48 if k == scene_idx else 0.18,
                height=0.1,
                corner_radius=0.05,
                stroke_width=0,
                fill_color=theme["accent"] if k == scene_idx else theme["border"],
                fill_opacity=1.0 if k == scene_idx else 0.45,
            )
            dots.add(dot)
        dots.arrange(RIGHT, buff=0.1).next_to(title, DOWN, buff=0.18)

        self.add(title, dots)

        # Formula pill (optional)
        formula_group = None
        if formula:
            f_txt = _safe_text(formula, font_size=22, color=theme["accent_soft"], weight=MEDIUM, max_width=10.6)
            f_bg = RoundedRectangle(
                width=f_txt.width + 0.55,
                height=f_txt.height + 0.28,
                corner_radius=0.16,
                fill_color=theme["pill"],
                fill_opacity=0.95,
                stroke_color=theme["border"],
                stroke_width=1.2,
            )
            formula_group = VGroup(f_bg, f_txt)

        # Main visual stage
        visual = self._build_visual(layout, items, lo, hi, marks, theme)
        if visual is not None:
            visual.move_to(ORIGIN + UP * (0.28 if formula_group else 0.05))
            if visual.width > 12.6:
                visual.scale_to_fit_width(12.6)
            if visual.height > 3.2:
                visual.scale_to_fit_height(3.2)

        if formula_group is not None:
            if visual is not None:
                formula_group.next_to(visual, DOWN, buff=0.38)
            else:
                formula_group.move_to(ORIGIN + UP * 0.1)

        # Caption
        wrapped = "\n".join(textwrap.wrap(say_text, width=64)[:3])
        caption = _safe_text(wrapped, font_size=23, color=theme["soft"], max_width=12.0)
        caption.to_edge(DOWN, buff=0.45)

        anims = []
        if visual is not None:
            if layout == "bars":
                anims.append(LaggedStart(*[GrowFromEdge(obj, DOWN) for obj in visual], lag_ratio=0.12))
            else:
                anims.append(LaggedStart(*[FadeIn(obj, shift=UP * 0.22) for obj in visual], lag_ratio=0.08))
        if formula_group is not None:
            anims.append(FadeIn(formula_group, shift=UP * 0.12))
        anims.append(FadeIn(caption, shift=UP * 0.1))

        anim_time = min(1.3, max(0.65, seconds * 0.28))
        self.play(*anims, run_time=anim_time)
        self.wait(max(0.4, seconds - anim_time))

    def _build_visual(self, layout: str, items: list, lo: int, hi: int, marks: dict, theme: dict):
        if not items:
            return None

        if layout == "bars":
            return self._build_bars(items, lo, hi, marks, theme)
        if layout == "flow":
            return self._build_flow(items, lo, hi, marks, theme)
        if layout == "concept":
            return self._build_concept(items, lo, hi, marks, theme)
        return self._build_array(items, lo, hi, marks, theme)

    def _build_array(self, items: list, lo: int, hi: int, marks: dict, theme: dict):
        boxes = VGroup()
        for i, val in enumerate(items):
            mark = marks.get(str(i))
            is_active = lo <= i <= hi
            width = max(1.08, min(2.0, 0.34 * len(str(val)) + 0.55))
            sq = RoundedRectangle(
                width=width,
                height=1.05,
                corner_radius=0.16,
                fill_color=theme["accent"] if mark else theme["card"],
                fill_opacity=0.95 if (mark or is_active) else 0.35,
                stroke_color=theme["accent_soft"] if mark else theme["border"],
                stroke_width=2.6 if mark else 1.6,
            )
            lbl = _safe_text(
                str(val),
                font_size=29,
                color="#ffffff" if mark else theme["ink"],
                weight=BOLD if mark else MEDIUM,
                max_width=width - 0.22,
            ).move_to(sq)
            cell = VGroup(sq, lbl)
            if mark:
                tag = _safe_text(str(mark), font_size=19, color=theme["accent_soft"], weight=BOLD, max_width=width + 0.2)
                tag.next_to(sq, DOWN, buff=0.14)
                cell.add(tag)
            if not is_active:
                cell.set_opacity(0.28)
            boxes.add(cell)
        boxes.arrange(RIGHT, buff=0.16, aligned_edge=UP)
        return boxes

    def _build_flow(self, items: list, lo: int, hi: int, marks: dict, theme: dict):
        group = VGroup()
        for i, val in enumerate(items):
            mark = marks.get(str(i))
            is_active = lo <= i <= hi
            width = max(1.85, min(2.5, 0.16 * len(str(val)) + 0.9))
            card = RoundedRectangle(
                width=width,
                height=1.18,
                corner_radius=0.22,
                fill_color=theme["accent"] if mark else theme["card"],
                fill_opacity=0.96 if is_active else 0.4,
                stroke_color=theme["accent_soft"] if mark else theme["border"],
                stroke_width=2.6 if mark else 1.6,
            )
            lbl = _safe_text(str(val), font_size=24, color="#ffffff" if mark else theme["ink"], weight=MEDIUM, max_width=width - 0.3)
            lbl.move_to(card)
            node = VGroup(card, lbl)
            if mark:
                badge = _safe_text(str(mark), font_size=17, color=theme["accent_soft"], weight=BOLD)
                badge.next_to(card, DOWN, buff=0.14)
                node.add(badge)
            if not is_active:
                node.set_opacity(0.32)
            group.add(node)
            if i < len(items) - 1:
                arr = Arrow(ORIGIN, RIGHT * 0.48, buff=0, stroke_width=3.2, color=theme["border"], max_tip_length_to_length_ratio=0.35)
                group.add(arr)
        group.arrange(RIGHT, buff=0.12, aligned_edge=ORIGIN)
        return group

    def _build_bars(self, items: list, lo: int, hi: int, marks: dict, theme: dict):
        nums = []
        for x in items:
            digits = "".join(ch for ch in str(x) if ch.isdigit() or ch == ".")
            try:
                nums.append(max(0.5, float(digits)))
            except ValueError:
                nums.append(1.0)
        max_val = max(nums) if nums else 1.0
        bars = VGroup()
        for i, (val, num) in enumerate(zip(items, nums)):
            mark = marks.get(str(i))
            is_active = lo <= i <= hi
            h = 0.55 + 2.05 * (num / max_val)
            rect = RoundedRectangle(
                width=1.15,
                height=h,
                corner_radius=0.12,
                fill_color=theme["accent"] if (mark or is_active) else theme["card"],
                fill_opacity=0.95 if is_active else 0.35,
                stroke_color=theme["accent_soft"] if mark else theme["border"],
                stroke_width=2.0,
            )
            num_lbl = _safe_text(str(val), font_size=24, color=theme["ink"], weight=BOLD, max_width=1.1).next_to(rect, UP, buff=0.12)
            col = VGroup(rect, num_lbl)
            if mark:
                cap = _safe_text(str(mark), font_size=18, color=theme["soft"], max_width=1.35).next_to(rect, DOWN, buff=0.12)
                col.add(cap)
            if not is_active:
                col.set_opacity(0.32)
            bars.add(col)
        bars.arrange(RIGHT, buff=0.35, aligned_edge=DOWN)
        return bars

    def _build_concept(self, items: list, lo: int, hi: int, marks: dict, theme: dict):
        cards = VGroup()
        for i, val in enumerate(items):
            mark = marks.get(str(i))
            is_active = lo <= i <= hi
            width = max(1.9, min(2.75, 0.17 * len(str(val)) + 1.05))
            card = RoundedRectangle(
                width=width,
                height=1.35,
                corner_radius=0.26,
                fill_color=theme["accent"] if mark else theme["card"],
                fill_opacity=0.96 if is_active else 0.35,
                stroke_color=theme["accent_soft"] if mark else theme["border"],
                stroke_width=2.4 if mark else 1.5,
            )
            lbl = _safe_text(str(val), font_size=26, color="#ffffff" if mark else theme["ink"], weight=BOLD, max_width=width - 0.32).move_to(card)
            item = VGroup(card, lbl)
            if mark:
                tag = _safe_text(str(mark), font_size=18, color=theme["accent_soft"], weight=MEDIUM).next_to(card, DOWN, buff=0.14)
                item.add(tag)
            if not is_active:
                item.set_opacity(0.3)
            cards.add(item)
        cards.arrange(RIGHT, buff=0.28, aligned_edge=UP)
        return cards


class SkyIntroScene(Scene):
    def construct(self):
        data = json.loads(os.environ["SKY_SCENE"])
        theme = THEMES.get(data.get("theme", "navy"), THEMES["navy"])
        self.camera.background_color = theme["bg"]
        title = _safe_text(str(data.get("title") or "Sky Lesson"), font_size=46, color=theme["ink"], weight=BOLD, max_width=11.8)
        topic = _safe_text(str(data.get("topic") or "SKY STUDIO").upper(), font_size=20, color=theme["accent_soft"], weight=BOLD)
        topic.next_to(title, UP, buff=0.32)
        summary = _safe_text(str(data.get("summary") or ""), font_size=24, color=theme["soft"], max_width=10.8)
        summary.next_to(title, DOWN, buff=0.38)
        line = Line(LEFT * 2.2, RIGHT * 2.2, color=theme["accent"], stroke_width=4).next_to(title, DOWN, buff=0.16)
        group = VGroup(topic, title, line, summary)
        self.play(FadeIn(group, shift=UP * 0.25), run_time=0.9)
        self.wait(1.6)
        self.play(FadeOut(group), run_time=0.5)
