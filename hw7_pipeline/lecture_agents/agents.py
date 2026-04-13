"""
Lecture pipeline agents backed by Google Gemini (google-generativeai).
Each agent returns structured JSON-compatible dicts for downstream steps.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

import google.generativeai as genai


def _extract_json(text: str) -> dict[str, Any]:
    """Parse JSON from model output, stripping markdown fences if present."""
    text = text.strip()
    fence = re.match(r"^```(?:json)?\s*\n(.*)\n```\s*$", text, re.DOTALL | re.IGNORECASE)
    if fence:
        text = fence.group(1).strip()
    return json.loads(text)


class _GeminiJsonAgent:
    """Shared Gemini caller that expects a single JSON object in the response."""

    def __init__(self, model_name: str | None = None) -> None:
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            raise RuntimeError(
                "Set GEMINI_API_KEY or GOOGLE_API_KEY for non-mock pipeline runs."
            )
        genai.configure(api_key=api_key)
        self._model = genai.GenerativeModel(
            model_name or os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
        )

    def _generate_json(self, system_instruction: str, user_prompt: str) -> dict[str, Any]:
        prompt = f"{system_instruction.strip()}\n\n---\n\n{user_prompt.strip()}"
        response = self._model.generate_content(prompt)
        raw = (response.text or "").strip()
        return _extract_json(raw)


class StyleAgent(_GeminiJsonAgent):
    """Infers or defines lecture visual/tone style as JSON."""

    def run(self, context: str = "") -> dict[str, Any]:
        return self._generate_json(
            system_instruction=(
                "You are a design director for educational video lectures. "
                "Output ONLY valid JSON with keys: "
                "title (string), tone (string), visual_style (string), "
                "slide_aspect (string, e.g. 16:9), color_palette (array of hex color strings). "
                "No markdown, no commentary outside JSON."
            ),
            user_prompt=(
                "Propose a cohesive style for a university lecture titled "
                "'Lecture 17: AI Screenplays'. "
                f"Optional context from the instructor or slides:\n{context or '(none)'}"
            ),
        )


class PremiseAgent(_GeminiJsonAgent):
    """Produces premise / learning-goals JSON for the lecture."""

    def run(self, style: dict[str, Any], context: str = "") -> dict[str, Any]:
        return self._generate_json(
            system_instruction=(
                "You are an instructional designer. Output ONLY valid JSON with keys: "
                "title (string), summary (string, 2-4 sentences), "
                "learning_objectives (array of 3-6 short strings). "
                "No markdown, no extra text."
            ),
            user_prompt=(
                "Define the premise and learning objectives for this lecture.\n\n"
                f"Style JSON:\n{json.dumps(style, ensure_ascii=False)}\n\n"
                f"Additional context:\n{context or '(none)'}"
            ),
        )


class ArcAgent(_GeminiJsonAgent):
    """Builds a narrative arc across slides."""

    def run(
        self,
        premise: dict[str, Any],
        num_slides: int,
        slide_titles: list[str] | None = None,
    ) -> dict[str, Any]:
        titles_hint = (
            json.dumps(slide_titles, ensure_ascii=False)
            if slide_titles
            else "(infer generic section titles)"
        )
        return self._generate_json(
            system_instruction=(
                "You plan lecture flow. Output ONLY valid JSON with keys: "
                "acts (array of objects, each with: name (string), "
                "slide_start (int, 1-based), slide_end (int inclusive), beats (array of short strings)), "
                "total_slides (int, must match input). "
                "Acts must cover slides 1..total_slides without gaps or overlap. "
                "No markdown."
            ),
            user_prompt=(
                f"Premise JSON:\n{json.dumps(premise, ensure_ascii=False)}\n\n"
                f"Number of slides: {num_slides}\n"
                f"Optional slide titles: {titles_hint}"
            ),
        )


class SlideDescriptionAgent(_GeminiJsonAgent):
    """One description per slide (visual + teaching intent)."""

    def run(
        self,
        premise: dict[str, Any],
        arc: dict[str, Any],
        num_slides: int,
    ) -> dict[str, Any]:
        return self._generate_json(
            system_instruction=(
                "You write concise slide descriptions for a lecture video. "
                "Output ONLY valid JSON: { \"slides\": [ "
                "{ \"slide_number\": int (1-based), \"title\": string, "
                "\"description\": string (2-4 sentences) } ] }. "
                "Include exactly num_slides entries in order. No markdown."
            ),
            user_prompt=(
                f"Premise:\n{json.dumps(premise, ensure_ascii=False)}\n\n"
                f"Arc:\n{json.dumps(arc, ensure_ascii=False)}\n\n"
                f"Produce descriptions for exactly {num_slides} slides."
            ),
        )


class NarrationAgent(_GeminiJsonAgent):
    """Spoken narration script aligned with slide descriptions."""

    def run(
        self,
        slide_description: dict[str, Any],
        style: dict[str, Any],
        words_per_minute: int = 150,
    ) -> dict[str, Any]:
        return self._generate_json(
            system_instruction=(
                "You write spoken lecture narration. Output ONLY valid JSON: "
                "{ \"slides\": [ { \"slide_number\": int, \"narration\": string, "
                "\"duration_seconds\": number (estimate from length at ~"
                f"{words_per_minute} wpm) } ] }. "
                "Match every slide_number from the input. No markdown."
            ),
            user_prompt=(
                f"Style:\n{json.dumps(style, ensure_ascii=False)}\n\n"
                "Slide descriptions:\n"
                f"{json.dumps(slide_description, ensure_ascii=False)}"
            ),
        )
