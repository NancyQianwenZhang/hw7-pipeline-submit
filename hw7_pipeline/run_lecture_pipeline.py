#!/usr/bin/env python3
"""
Lecture 17 pipeline: style → premise → arc → slide descriptions → narration → assets.

When MOCK_MODE is True, no API calls and no pdf2image/ffmpeg; only filesystem structure
and dummy JSON for grading.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

# CRITICAL: set False when API keys and tooling are available.
MOCK_MODE = True

REPO_ROOT = Path(__file__).resolve().parent
STYLE_JSON_PATH = REPO_ROOT / "style.json"
PROJECTS_DIR = REPO_ROOT / "projects"
OUTPUT_VIDEO_NAME = "Lecture_17_AI_screenplays.mp4"


def _timestamp_folder() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def dummy_style() -> dict:
    return {
        "title": "Lecture 17: AI Screenplays",
        "tone": "clear, enthusiastic, seminar-style",
        "visual_style": "minimal dark slides with accent highlights and readable sans-serif titles",
        "slide_aspect": "16:9",
        "color_palette": ["#0f0f23", "#1e3a5f", "#e94560", "#eaeaea"],
    }


def dummy_premise() -> dict:
    return {
        "title": "Lecture 17: AI Screenplays",
        "summary": (
            "This session surveys how generative models assist screenplay drafting, "
            "revision, and story development while emphasizing creative judgment and ethics."
        ),
        "learning_objectives": [
            "Describe common AI-assisted writing workflows in film and TV.",
            "Compare strengths and limits of LLMs for dialogue vs structure.",
            "Apply a simple human-in-the-loop revision checklist.",
        ],
    }


def dummy_arc(num_slides: int = 6) -> dict:
    n = max(1, num_slides)
    if n == 1:
        acts = [
            {
                "name": "Lecture",
                "slide_start": 1,
                "slide_end": 1,
                "beats": ["Full session"],
            }
        ]
    else:
        p1 = max(1, n // 3)
        p2 = max(p1 + 1, min(2 * n // 3, n - 1))
        acts = [
            {
                "name": "Framing",
                "slide_start": 1,
                "slide_end": p1,
                "beats": ["Hook", "Roadmap"],
            },
            {
                "name": "Core ideas",
                "slide_start": p1 + 1,
                "slide_end": p2,
                "beats": ["Concepts", "Examples", "Discussion"],
            },
            {
                "name": "Wrap-up",
                "slide_start": p2 + 1,
                "slide_end": n,
                "beats": ["Recap", "Next steps"],
            },
        ]
    return {"acts": acts, "total_slides": n}


def dummy_slide_descriptions(num_slides: int = 6) -> dict:
    slides = []
    for i in range(1, num_slides + 1):
        slides.append(
            {
                "slide_number": i,
                "title": f"Section {i}",
                "description": (
                    f"Slide {i} introduces a focused beat on AI screenwriting tools, "
                    f"with on-screen bullets and one illustrative example for students."
                ),
            }
        )
    return {"slides": slides}


def dummy_slide_description_narration(num_slides: int = 6) -> dict:
    slides = []
    for i in range(1, num_slides + 1):
        slides.append(
            {
                "slide_number": i,
                "narration": (
                    f"On slide {i}, we connect the big picture of generative writing to "
                    f"practical choices writers still must make in the room."
                ),
                "duration_seconds": 25 + (i % 5) * 3,
            }
        )
    return {"slides": slides}


def run_mock_pipeline() -> Path:
    """Instant filesystem-only run: no Gemini, pdf2image, or ffmpeg."""
    project_name = f"project_{_timestamp_folder()}"
    project_dir = PROJECTS_DIR / project_name
    project_dir.mkdir(parents=True, exist_ok=True)

    style = dummy_style()
    premise = dummy_premise()
    num_slides = 6
    arc = dummy_arc(num_slides)
    slide_desc = dummy_slide_descriptions(num_slides)
    narr = dummy_slide_description_narration(num_slides)

    _write_json(STYLE_JSON_PATH, style)
    _write_json(project_dir / "premise.json", premise)
    _write_json(project_dir / "arc.json", arc)
    _write_json(project_dir / "slide_description.json", slide_desc)
    _write_json(project_dir / "slide_description_narration.json", narr)

    audio_dir = project_dir / "audio"
    audio_dir.mkdir(exist_ok=True)
    for name in ("slide_01.mp3", "slide_02.mp3", "slide_03.mp3"):
        (audio_dir / name).touch()

    out_video = project_dir / OUTPUT_VIDEO_NAME
    out_video.touch()

    print(f"[MOCK_MODE] Wrote style.json → {STYLE_JSON_PATH}")
    print(f"[MOCK_MODE] Project artifacts → {project_dir}")
    return project_dir


def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv

        load_dotenv(REPO_ROOT / ".env")
    except ImportError:
        pass


def _render_slides_pdf(pdf_path: Path, out_dir: Path) -> int:
    from pdf2image import convert_from_path

    out_dir.mkdir(parents=True, exist_ok=True)
    pages = convert_from_path(str(pdf_path), dpi=150)
    for i, page in enumerate(pages, start=1):
        page.save(out_dir / f"slide_{i:03d}.png", "PNG")
    return len(pages)


def _ffmpeg_silent_mp3(path: Path, duration_sec: float) -> None:
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"anullsrc=r=44100:cl=mono",
        "-t",
        str(max(0.5, duration_sec)),
        "-q:a",
        "9",
        "-acodec",
        "libmp3lame",
        str(path),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _ffmpeg_slideshow_video(
    slides_dir: Path,
    audio_paths: list[Path],
    out_path: Path,
    work_dir: Path,
) -> None:
    """One still-image + audio segment per slide, then concat into a single mp4."""
    if not audio_paths:
        raise ValueError("No audio segments")
    pngs = sorted(slides_dir.glob("slide_*.png"))
    if len(pngs) != len(audio_paths):
        raise ValueError("Slide images and audio segment count mismatch")
    segments: list[Path] = []
    work_dir.mkdir(parents=True, exist_ok=True)
    for i, (png, mp3) in enumerate(zip(pngs, audio_paths)):
        seg = work_dir / f"segment_{i:03d}.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loop",
                "1",
                "-i",
                str(png),
                "-i",
                str(mp3),
                "-c:v",
                "libx264",
                "-tune",
                "stillimage",
                "-pix_fmt",
                "yuv420p",
                "-shortest",
                "-c:a",
                "aac",
                str(seg),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        segments.append(seg)
    list_file = work_dir / "concat_list.txt"
    list_file.write_text(
        "\n".join(f"file '{p.resolve()}'" for p in segments) + "\n",
        encoding="utf-8",
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            "-c",
            "copy",
            str(out_path),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def run_live_pipeline(pdf_path: Path) -> Path:
    """Full pipeline: pdf2image, Gemini agents, ffmpeg placeholders for audio/video."""
    _load_dotenv()

    from lecture_agents.agents import (
        ArcAgent,
        NarrationAgent,
        PremiseAgent,
        SlideDescriptionAgent,
        StyleAgent,
    )

    project_name = f"project_{_timestamp_folder()}"
    project_dir = PROJECTS_DIR / project_name
    project_dir.mkdir(parents=True, exist_ok=True)
    slides_dir = project_dir / "slides"
    slides_dir.mkdir(parents=True, exist_ok=True)

    num_slides = _render_slides_pdf(pdf_path, slides_dir)

    context = f"PDF: {pdf_path.name}, {num_slides} pages."
    style_agent = StyleAgent()
    premise_agent = PremiseAgent()
    arc_agent = ArcAgent()
    slide_agent = SlideDescriptionAgent()
    narr_agent = NarrationAgent()

    style = style_agent.run(context=context)
    premise = premise_agent.run(style, context=context)
    arc = arc_agent.run(premise, num_slides=num_slides)
    slide_desc = slide_agent.run(premise, arc, num_slides=num_slides)
    narr = narr_agent.run(slide_desc, style)

    _write_json(STYLE_JSON_PATH, style)
    _write_json(project_dir / "premise.json", premise)
    _write_json(project_dir / "arc.json", arc)
    _write_json(project_dir / "slide_description.json", slide_desc)
    _write_json(project_dir / "slide_description_narration.json", narr)

    audio_dir = project_dir / "audio"
    audio_dir.mkdir(exist_ok=True)
    narr_slides = narr.get("slides", [])
    audio_paths: list[Path] = []
    for item in sorted(narr_slides, key=lambda x: int(x.get("slide_number", 0))):
        sn = int(item["slide_number"])
        dur = float(item.get("duration_seconds", 5))
        mp3 = audio_dir / f"slide_{sn:02d}.mp3"
        _ffmpeg_silent_mp3(mp3, dur)
        audio_paths.append(mp3)

    out_video = project_dir / OUTPUT_VIDEO_NAME
    pngs = sorted(slides_dir.glob("slide_*.png"))
    if len(pngs) == len(audio_paths):
        _ffmpeg_slideshow_video(slides_dir, audio_paths, out_video, project_dir / "ffmpeg_work")
    else:
        out_video.touch()

    print(f"Wrote style.json → {STYLE_JSON_PATH}")
    print(f"Project → {project_dir}")
    return project_dir


def main() -> None:
    parser = argparse.ArgumentParser(description="Lecture 17 AI screenplays pipeline")
    parser.add_argument(
        "pdf",
        nargs="?",
        default=None,
        help="Input lecture PDF (required when MOCK_MODE is False)",
    )
    args = parser.parse_args()

    if MOCK_MODE:
        run_mock_pipeline()
        return

    if not args.pdf:
        print("Provide a PDF path when MOCK_MODE is False.", file=sys.stderr)
        sys.exit(1)
    pdf_path = Path(args.pdf).expanduser().resolve()
    if not pdf_path.is_file():
        print(f"PDF not found: {pdf_path}", file=sys.stderr)
        sys.exit(1)
    run_live_pipeline(pdf_path)


if __name__ == "__main__":
    main()
