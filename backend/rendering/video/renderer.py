import json
import logging
import os
from pathlib import Path
import subprocess
import textwrap

from PIL import Image, ImageDraw, ImageFont

from uploads.validators import _resolve_ffmpeg, _resolve_ffprobe

logger = logging.getLogger(__name__)

VIDEO_WIDTH = 1280
VIDEO_HEIGHT = 720
VIDEO_FPS = 30
SLIDE_TAIL_PAUSE_SECONDS = 0.35

THEME_PALETTES = {
    "executive_slate": {
        "bg": "#0F172A",
        "card": "#1E293B",
        "border": "#334155",
        "accent": "#6366F1",
        "accent_soft": "#312E81",
        "title": "#F8FAFC",
        "body": "#E2E8F0",
        "muted": "#94A3B8",
    },
    "academic_light": {
        "bg": "#F8FAFC",
        "card": "#FFFFFF",
        "border": "#CBD5E1",
        "accent": "#0369A1",
        "accent_soft": "#E0F2FE",
        "title": "#0F172A",
        "body": "#1E293B",
        "muted": "#64748B",
    },
    "modern_teal": {
        "bg": "#042F2E",
        "card": "#0F3F3C",
        "border": "#115E59",
        "accent": "#14B8A6",
        "accent_soft": "#134E4A",
        "title": "#ECFEFF",
        "body": "#CCFBF1",
        "muted": "#99F6E4",
    },
}


class VideoRenderError(Exception):
    """User-safe error raised when slide-to-video rendering fails."""

    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(message)


def _load_font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    windir = Path(os.environ.get("WINDIR", "C:\\Windows")) / "Fonts"
    candidates = (
        ["segoeuib.ttf", "arialbd.ttf", "calibrib.ttf"]
        if bold
        else ["segoeui.ttf", "arial.ttf", "calibri.ttf"]
    )
    for name in candidates:
        font_path = windir / name
        if font_path.is_file():
            try:
                return ImageFont.truetype(str(font_path), size=size)
            except OSError:
                continue
    for linux_path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if Path(linux_path).is_file():
            try:
                return ImageFont.truetype(linux_path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_width: int, max_lines: int) -> list[str]:
    cleaned = " ".join((text or "").split()).strip()
    if not cleaned:
        return []
    words = cleaned.split(" ")
    lines: list[str] = []
    current = ""
    for word in words:
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=font) <= max_width:
            current = trial
        else:
            if current:
                lines.append(current)
            else:
                # Word itself is wider than max_width -> hard wrap
                lines.extend(textwrap.wrap(word, width=max(10, int(max_width / 12))))
                current = ""
                continue
            current = word
        if len(lines) >= max_lines:
            break
    if current and len(lines) < max_lines:
        lines.append(current)
    if len(lines) == max_lines and words:
        joined_len = sum(len(line.split(" ")) for line in lines)
        if joined_len < len(words) and len(lines[-1]) > 3:
            lines[-1] = lines[-1][:-3].rstrip() + "..."
    return lines[:max_lines]


def render_slide_image(
    slide,
    *,
    slide_index: int,
    total_slides: int,
    theme: str,
    project_title: str,
    output_path: Path,
) -> Path:
    """Render a crisp 16:9 slide frame PNG matching the project's theme and slide content."""
    palette = THEME_PALETTES.get(theme, THEME_PALETTES["executive_slate"])
    img = Image.new("RGB", (VIDEO_WIDTH, VIDEO_HEIGHT), color=palette["bg"])
    draw = ImageDraw.Draw(img)

    font_header = _load_font(20, bold=True)
    font_badge = _load_font(18, bold=True)
    font_hero_title = _load_font(46, bold=True)
    font_title = _load_font(36, bold=True)
    font_bullet = _load_font(25, bold=False)
    font_body = _load_font(21, bold=False)
    font_footer = _load_font(17, bold=False)

    # Top accent strip
    draw.rectangle([(0, 0), (VIDEO_WIDTH, 8)], fill=palette["accent"])

    # Header bar
    proj_label = _wrap_text(draw, project_title or "Presentation", font_header, 760, 1)
    draw.text((64, 34), proj_label[0] if proj_label else "Presentation", fill=palette["muted"], font=font_header)

    slide_badge = f"Slide {slide_index} / {total_slides}"
    badge_w = int(draw.textlength(slide_badge, font=font_badge)) + 32
    badge_x1 = VIDEO_WIDTH - 64 - badge_w
    draw.rounded_rectangle(
        [(badge_x1, 28), (VIDEO_WIDTH - 64, 66)],
        radius=18,
        fill=palette["accent_soft"],
        outline=palette["accent"],
        width=2,
    )
    draw.text((badge_x1 + 16, 36), slide_badge, fill=palette["title"], font=font_badge)

    key_points = [str(pt).strip() for pt in (slide.key_points_json or []) if str(pt).strip()]
    explanation = " ".join((slide.explanation or "").split()).strip()

    if slide.layout == "title" and slide_index == 1:
        # Hero title card layout
        draw.rounded_rectangle(
            [(64, 110), (VIDEO_WIDTH - 64, VIDEO_HEIGHT - 84)],
            radius=24,
            fill=palette["card"],
            outline=palette["border"],
            width=2,
        )
        draw.rectangle([(104, 160), (112, 340)], fill=palette["accent"])
        title_lines = _wrap_text(draw, slide.title, font_hero_title, VIDEO_WIDTH - 280, 3)
        y = 164
        for line in title_lines:
            draw.text((140, y), line, fill=palette["title"], font=font_hero_title)
            y += 58

        y += 28
        for pt in key_points[:4]:
            pt_lines = _wrap_text(draw, f"•  {pt}", font_bullet, VIDEO_WIDTH - 280, 2)
            for pl in pt_lines:
                draw.text((140, y), pl, fill=palette["body"], font=font_bullet)
                y += 36
            y += 6

        if explanation and y < VIDEO_HEIGHT - 160:
            exp_lines = _wrap_text(draw, explanation, font_body, VIDEO_WIDTH - 280, 3)
            y += 12
            for el in exp_lines:
                draw.text((140, y), el, fill=palette["muted"], font=font_body)
                y += 30
    else:
        # Standard content slide
        title_lines = _wrap_text(draw, slide.title, font_title, VIDEO_WIDTH - 128, 2)
        y = 92
        for line in title_lines:
            draw.text((64, y), line, fill=palette["title"], font=font_title)
            y += 46

        draw.line([(64, y + 8), (VIDEO_WIDTH - 64, y + 8)], fill=palette["border"], width=2)
        y += 28

        # Main bullet card
        card_bottom = VIDEO_HEIGHT - 168 if explanation else VIDEO_HEIGHT - 82
        draw.rounded_rectangle(
            [(64, y), (VIDEO_WIDTH - 64, card_bottom)],
            radius=20,
            fill=palette["card"],
            outline=palette["border"],
            width=2,
        )

        bullet_y = y + 28
        for pt in key_points[:6]:
            if bullet_y > card_bottom - 48:
                break
            draw.ellipse([(94, bullet_y + 10), (106, bullet_y + 22)], fill=palette["accent"])
            pt_lines = _wrap_text(draw, pt, font_bullet, VIDEO_WIDTH - 210, 2)
            for pl in pt_lines:
                draw.text((124, bullet_y), pl, fill=palette["body"], font=font_bullet)
                bullet_y += 34
            bullet_y += 12

        if explanation:
            exp_top = card_bottom + 18
            draw.rounded_rectangle(
                [(64, exp_top), (VIDEO_WIDTH - 64, VIDEO_HEIGHT - 64)],
                radius=14,
                fill=palette["accent_soft"],
                outline=palette["border"],
                width=1,
            )
            exp_lines = _wrap_text(draw, explanation, font_body, VIDEO_WIDTH - 176, 3)
            ey = exp_top + 14
            for el in exp_lines:
                draw.text((88, ey), el, fill=palette["body"], font=font_body)
                ey += 26

    # Footer
    draw.text(
        (64, VIDEO_HEIGHT - 42),
        f"VoicePresenter AI  •  {slide.layout.replace('_', ' ').title()}",
        fill=palette["muted"],
        font=font_footer,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format="PNG")
    return output_path


def probe_media_info(media_path: Path) -> dict:
    """Inspect duration and stream metadata via ffprobe."""
    ffprobe_bin = _resolve_ffprobe()
    proc = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(media_path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
        check=False,
    )
    if proc.returncode != 0 or not (proc.stdout or "").strip():
        raise VideoRenderError("MEDIA_PROBE_FAILED", "Could not inspect generated media stream.")
    try:
        data = json.loads(proc.stdout)
    except ValueError as exc:
        raise VideoRenderError("MEDIA_PROBE_FAILED", "Invalid ffprobe metadata output.") from exc
    return data


def render_narrated_video(
    *,
    slides_with_audio: list[tuple[object, Path]],
    theme: str,
    project_title: str,
    output_mp4_path: Path,
    work_dir: Path,
    on_slide_progress=None,
) -> dict:
    """Render each slide + its synchronized F5-TTS WAV track into a unified 16:9 H.264/AAC MP4 video."""
    if not slides_with_audio:
        raise VideoRenderError("NO_SLIDES", "No approved slides with narration audio are available to render.")

    ffmpeg_bin = _resolve_ffmpeg()
    work_dir.mkdir(parents=True, exist_ok=True)
    segments: list[Path] = []
    total_slides = len(slides_with_audio)

    for idx, (slide, audio_path) in enumerate(slides_with_audio, start=1):
        if not audio_path.is_file() or audio_path.stat().st_size <= 44:
            raise VideoRenderError(
                "MISSING_SLIDE_AUDIO",
                f"Narration audio for Slide {slide.slide_order} is missing or empty.",
            )

        slide_png = work_dir / f"slide_{idx:03d}.png"
        render_slide_image(
            slide,
            slide_index=idx,
            total_slides=total_slides,
            theme=theme,
            project_title=project_title,
            output_path=slide_png,
        )

        seg_mp4 = work_dir / f"seg_{idx:03d}.mp4"
        cmd = [
            ffmpeg_bin,
            "-y",
            "-v",
            "error",
            "-loop",
            "1",
            "-framerate",
            str(VIDEO_FPS),
            "-i",
            str(slide_png),
            "-i",
            str(audio_path),
            "-filter_complex",
            (
                "[1:a]aresample=44100,"
                "aformat=sample_fmts=fltp:channel_layouts=mono,"
                f"apad=pad_dur={SLIDE_TAIL_PAUSE_SECONDS:.2f}[a]"
            ),
            "-map",
            "0:v",
            "-map",
            "[a]",
            "-c:v",
            "libx264",
            "-tune",
            "stillimage",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(VIDEO_FPS),
            "-preset",
            "veryfast",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            str(seg_mp4),
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                check=False,
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise VideoRenderError(
                "VIDEO_RENDER_FAILED",
                f"Rendering Slide {slide.slide_order} timed out or failed.",
            ) from exc

        if proc.returncode != 0 or not seg_mp4.is_file() or seg_mp4.stat().st_size == 0:
            logger.warning("FFmpeg segment encode failed on slide %s: %s", slide.slide_order, proc.stderr[:300])
            raise VideoRenderError(
                "VIDEO_RENDER_FAILED",
                f"Failed encoding video segment for Slide {slide.slide_order}.",
            )

        segments.append(seg_mp4)
        if on_slide_progress:
            on_slide_progress(idx, total_slides, slide)

    concat_list_path = work_dir / "concat.txt"
    concat_lines = [f"file '{seg.resolve().as_posix()}'" for seg in segments]
    concat_list_path.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

    output_mp4_path.parent.mkdir(parents=True, exist_ok=True)
    concat_cmd = [
        ffmpeg_bin,
        "-y",
        "-v",
        "error",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_list_path),
        "-c",
        "copy",
        "-movflags",
        "+faststart",
        str(output_mp4_path),
    ]
    try:
        concat_proc = subprocess.run(
            concat_cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise VideoRenderError("VIDEO_CONCAT_FAILED", "Timed out assembling final MP4 video.") from exc

    if concat_proc.returncode != 0 or not output_mp4_path.is_file() or output_mp4_path.stat().st_size == 0:
        logger.warning("FFmpeg concat failed: %s", concat_proc.stderr[:300])
        raise VideoRenderError("VIDEO_CONCAT_FAILED", "Failed assembling final narrated MP4 video.")

    probe = probe_media_info(output_mp4_path)
    streams = probe.get("streams") or []
    has_video = any(s.get("codec_type") == "video" for s in streams)
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    if not has_video or not has_audio:
        raise VideoRenderError(
            "VIDEO_VALIDATION_FAILED",
            "Rendered MP4 deliverable is missing a valid video or audio track.",
        )

    raw_dur = (probe.get("format") or {}).get("duration")
    try:
        duration_seconds = round(max(0.5, float(raw_dur)), 2)
    except (TypeError, ValueError):
        duration_seconds = 0.0

    return {
        "duration_seconds": duration_seconds,
        "width": VIDEO_WIDTH,
        "height": VIDEO_HEIGHT,
        "slide_count": total_slides,
        "file_size_bytes": output_mp4_path.stat().st_size,
    }
