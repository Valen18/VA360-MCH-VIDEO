"""
Bridge: Converts Channel DB config → pipeline config.json and runs the pipeline.
This is the glue between the webapp and the generation pipeline.
"""

import os
import sys
import json
import datetime
import subprocess
import re

import sqlite3

FONT_PATH = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "pipeline", "fonts", "bold_font.ttf"
))

WEBAPP_ROOT = os.path.dirname(os.path.abspath(__file__))
PIPELINE_ROOT = os.path.abspath(os.path.join(WEBAPP_ROOT, "..", "pipeline"))
VENV_PYTHON = os.path.abspath(os.path.join(WEBAPP_ROOT, "..", "MoneyPrinterV2", "venv", "Scripts", "python.exe"))
DB_PATH = os.path.join(WEBAPP_ROOT, "pipeline.db")


def _generate_thumbnail(video_path: str, title: str, assets_dir: str) -> str | None:
    """
    Extract the most visually interesting frame from the first 3 seconds of the video,
    overlay bold title text, save as thumbnail.jpg and return its path.
    """
    try:
        import numpy as np
        from moviepy.video.io.VideoFileClip import VideoFileClip
        from PIL import Image, ImageDraw, ImageFont

        thumbnail_path = os.path.join(assets_dir, "thumbnail.jpg")

        with VideoFileClip(video_path) as clip:
            fps = clip.fps or 30
            end_time = min(3.0, clip.duration)
            n_frames = max(1, int(end_time * fps))
            step = max(1, n_frames // 20)  # Sample up to 20 candidate frames

            best_frame = None
            best_score = -1

            for frame_idx in range(0, n_frames, step):
                t = frame_idx / fps
                try:
                    frame = clip.get_frame(t)
                except Exception:
                    continue
                arr = np.array(frame, dtype=np.float32)
                # Score = color variance (visually interesting frames have high variance)
                score = float(np.var(arr))
                if score > best_score:
                    best_score = score
                    best_frame = frame

        if best_frame is None:
            return None

        img = Image.fromarray(best_frame)
        draw = ImageDraw.Draw(img)

        # Prepare title text — at most 4 words
        words = title.split()
        short_title = " ".join(words[:4]).upper()

        img_w, img_h = img.size
        font_size = max(60, img_w // 10)

        try:
            font = ImageFont.truetype(FONT_PATH, font_size)
        except Exception:
            font = ImageFont.load_default()

        # Wrap text if too wide
        max_width = int(img_w * 0.9)
        lines = []
        line_words = short_title.split()
        current_line = ""
        for word in line_words:
            test = (current_line + " " + word).strip()
            bbox = draw.textbbox((0, 0), test, font=font)
            if bbox[2] - bbox[0] <= max_width:
                current_line = test
            else:
                if current_line:
                    lines.append(current_line)
                current_line = word
        if current_line:
            lines.append(current_line)

        text_block = "\n".join(lines)
        stroke_w = max(3, font_size // 15)

        # Position: bottom 25% area
        total_bbox = draw.textbbox((0, 0), text_block, font=font, stroke_width=stroke_w)
        text_h = total_bbox[3] - total_bbox[1]
        text_w = total_bbox[2] - total_bbox[0]
        x = (img_w - text_w) // 2
        y = int(img_h * 0.68) - text_h // 2

        draw.text((x, y), text_block, font=font, fill="#FFFF00",
                  stroke_width=stroke_w, stroke_fill="#000000", align="center")

        img.save(thumbnail_path, "JPEG", quality=92)
        return thumbnail_path

    except Exception as exc:
        print(f"[thumbnail] Error generating thumbnail: {exc}", flush=True)
        return None


def _update_video(video_id, **fields):
    """Update video record directly with sqlite3 (thread-safe, no Flask needed)."""
    if not fields:
        return
    set_clause = ", ".join(f"{k} = ?" for k in fields)
    values = list(fields.values()) + [video_id]
    conn = sqlite3.connect(DB_PATH)
    conn.execute(f"UPDATE video SET {set_clause} WHERE id = ?", values)
    conn.commit()
    conn.close()


def channel_to_config(channel) -> dict:
    """Convert a Channel ORM object to a pipeline config dict."""
    return {
        "channel": channel.name,
        "niche": channel.niche or "",
        "language": channel.language or "English",

        "video": {
            "width": 1080,
            "height": 1920,
            "fps": channel.video_fps,
            "duration_target": channel.video_duration_target,
            "bitrate": channel.video_bitrate,
        },

        "llm": {
            "ollama_base_url": channel.llm_base_url,
            "model": channel.llm_model,
            "system_prompt": channel.system_prompt or "",
        },

        "images": {
            "api_base_url": "https://generativelanguage.googleapis.com/v1beta",
            "api_key_env": "GEMINI_API_KEY",
            "model": channel.image_model,
            "aspect_ratio": channel.image_aspect_ratio,
        },

        "tts": {
            "voice": channel.tts_voice,
            "rate": channel.tts_rate,
            "pitch": channel.tts_pitch,
            "use_ssml": channel.tts_use_ssml,
        },

        "subtitles": {
            "font": f"fonts/{channel.subtitle_font}",
            "fontsize": channel.subtitle_size,
            "color": channel.subtitle_color,
            "stroke_color": channel.subtitle_stroke_color,
            "stroke_width": channel.subtitle_stroke_width,
            "position_y_pct": channel.subtitle_position_y,
            "max_chars_per_line": 12,
        },

        "music": {
            "default_volume": channel.music_volume,
            "directory": "music",
            "style": channel.music_style,
        },

        "overlay": {
            "enabled": channel.overlay_enabled,
            "source": "overlays/particles_01.mp4",
            "opacity": channel.overlay_opacity,
            "blend_mode": channel.overlay_blend,
        },

        "animation": {
            "wan2gp_root": "../Wan2GP",
            "max_animated_pct": channel.animation_max_pct,
            "resolution": channel.animation_resolution,
            "steps": channel.animation_steps,
            "video_length": 81,
            "fps": 16,
        },

        "schedule": {
            "timezone": channel.schedule_timezone,
            "generate_window_start": channel.schedule_start,
            "generate_window_end": channel.schedule_end,
        },
    }


def run_pipeline_for_video(config, video_data, channel_data, app):
    """
    Generate a video using the pipeline with the channel's config.

    Args:
        config: dict — pipeline config (already converted from Channel ORM)
        video_data: dict with id, topic (plain values, thread-safe)
        channel_data: dict with id, name, animation_enabled (plain values, thread-safe)
        app: Flask app for app_context
    """
    from scheduler_status import log, update_video_progress, clear_video_progress

    video_id = video_data["id"]
    video_topic = video_data["topic"]
    channel_name = channel_data["name"]
    channel_animation_enabled = channel_data["animation_enabled"]

    # Create or reuse project dir (resume support)
    # CRITICAL: check DB for existing output_dir first (video_data might be stale)
    import sqlite3 as _sql
    _conn = _sql.connect(DB_PATH)
    row = _conn.execute("SELECT output_dir FROM video WHERE id=?", (video_id,)).fetchone()
    _conn.close()
    db_output_dir = row[0] if row and row[0] else None

    existing_dir = db_output_dir or video_data.get("output_dir")
    if existing_dir and os.path.isdir(existing_dir):
        project_dir = existing_dir
        log(f"Resuming in: {os.path.basename(project_dir)}", "info", channel_name, video_id)
    else:
        date_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_topic = re.sub(r"[^\w]", "_", video_topic)[:30]
        safe_channel = re.sub(r"[^\w]", "_", channel_name)[:20]
        project_dir = os.path.join(PIPELINE_ROOT, "output", f"{safe_channel}_{date_str}_{safe_topic}")
    os.makedirs(os.path.join(project_dir, "assets"), exist_ok=True)

    # Write channel-specific config (already a dict, no ORM needed)
    config_path = os.path.join(PIPELINE_ROOT, "config.json")

    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)

    # Strip emojis from topic for command line (Windows can't handle them)
    import unicodedata
    clean_topic = "".join(c for c in video_topic if unicodedata.category(c) != "So").strip()

    # Build command
    cmd = [VENV_PYTHON, os.path.join(PIPELINE_ROOT, "src", "run_pipeline.py"), clean_topic, "--output", project_dir]

    if not channel_animation_enabled:
        cmd.append("--skip-animation")

    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    env["KIE_API_KEY"] = os.environ.get("KIE_API_KEY", "")

    from scheduler_status import log, update_video_progress, clear_video_progress

    steps = [
        (1, "script", "Generating script with LLM..."),
        (2, "images", "Generating images with Gemini..."),
        (3, "animation", "Creating Ken Burns / AI animation..."),
        (4, "audio", "Generating voice narration..."),
        (5, "subtitles", "Generating word-level subtitles..."),
        (6, "compose", "Composing final video..."),
    ]

    import time as _time

    try:
        # Save output_dir and start time
        pipeline_start = _time.time()
        started_at = datetime.datetime.now().isoformat()
        _update_video(video_id, output_dir=project_dir, generation_started_at=started_at)

        log(f"Starting pipeline: {video_topic[:50]}", "info", channel_name, video_id)
        update_video_progress(video_id, "starting", 0, 6, "Initializing pipeline...")

        # Track time per step
        step_times = {}
        current_step_name = "init"
        step_start = _time.time()

        # Monitor the subprocess output for step progress
        process = subprocess.Popen(
            cmd, cwd=PIPELINE_ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, env=env, bufsize=1, encoding="utf-8", errors="replace",
        )

        current_step = 0
        for line in iter(process.stdout.readline, ""):
            line = line.strip()
            if not line:
                continue

            # Detect pipeline steps from output
            for step_num, step_name, step_desc in steps:
                if f"[{step_num}/6]" in line or f"[{step_num}/" in line:
                    # Record time for previous step
                    elapsed = round(_time.time() - step_start, 1)
                    step_times[current_step_name] = elapsed
                    # Start new step
                    current_step = step_num
                    current_step_name = step_name
                    step_start = _time.time()
                    update_video_progress(video_id, step_name, step_num, 6, step_desc)
                    log(step_desc, "step", channel_name, video_id)
                    break

            # Detect Wan animation step
            if "5b/6" in line or "Animating" in line and "Wan" in line:
                elapsed = round(_time.time() - step_start, 1)
                step_times[current_step_name] = elapsed
                current_step_name = "wan_animation"
                step_start = _time.time()
                log("Wan 2.1 I2V animation starting...", "step", channel_name, video_id)

            # Log interesting lines
            if any(kw in line.lower() for kw in ["error", "ok ->", "saved", "done", "scene", "generated"]):
                log(line[:120], "info", channel_name, video_id)

        process.wait(timeout=7200)

        # Record final step time
        elapsed = round(_time.time() - step_start, 1)
        step_times[current_step_name] = elapsed
        total_time = round(_time.time() - pipeline_start, 1)

        final_path = os.path.join(project_dir, "final.mp4")
        script_path = os.path.join(project_dir, "script.json")

        if process.returncode == 0 and os.path.exists(final_path):
            title = video_topic
            description = ""
            duration = None
            script_json_str = None

            alt_titles_json_str = None
            if os.path.exists(script_path):
                with open(script_path, "r", encoding="utf-8") as sf:
                    script_data = json.load(sf)
                script_json_str = json.dumps(script_data)
                title = script_data.get("title", video_topic)
                description = script_data.get("description", "")
                duration = script_data.get("audio", {}).get("actual_duration")
                alt_titles = script_data.get("alt_titles", [])
                if alt_titles:
                    alt_titles_json_str = json.dumps(alt_titles)

            step_times["total"] = total_time
            times_json = json.dumps(step_times)
            finished_at = datetime.datetime.now().isoformat()

            update_fields = dict(
                status="ready", video_path=final_path, output_dir=project_dir,
                title=(title[:200] if title else ""),
                description=(description[:500] if description else ""),
                duration_seconds=duration, script_json=script_json_str,
                generation_times=times_json, generation_finished_at=finished_at,
            )
            if alt_titles_json_str:
                update_fields["alt_titles_json"] = alt_titles_json_str

            _update_video(video_id, **update_fields)

            # Generate thumbnail automatically
            try:
                assets_dir = os.path.join(project_dir, "assets")
                os.makedirs(assets_dir, exist_ok=True)
                thumb_path = _generate_thumbnail(final_path, title or video_topic, assets_dir)
                if thumb_path:
                    _update_video(video_id, thumbnail_path=thumb_path)
                    log(f"Thumbnail generated: {os.path.basename(thumb_path)}", "info", channel_name, video_id)
            except Exception as thumb_exc:
                log(f"Thumbnail generation failed (non-fatal): {thumb_exc}", "info", channel_name, video_id)

            # Format times for log
            time_parts = [f"{k}:{v}s" for k, v in step_times.items() if k != "total"]
            log(f"Video ready ({total_time:.0f}s total: {', '.join(time_parts)})", "success", channel_name, video_id)
            update_video_progress(video_id, "done", 6, 6, "Video ready!")
        else:
            _update_video(video_id, status="failed")
            log(f"Pipeline failed (exit {process.returncode})", "error", channel_name, video_id)
            update_video_progress(video_id, "failed", 0, 6, "Pipeline failed")

    except subprocess.TimeoutExpired:
        log("Pipeline timed out (2h limit)", "error", channel_name, video_id)
        _update_video(video_id, status="failed")

    except Exception as e:
        log(f"Pipeline error: {e}", "error", channel_name, video_id)
        try:
            _update_video(video_id, status="failed")
        except Exception:
            pass

    finally:
        clear_video_progress(video_id)
