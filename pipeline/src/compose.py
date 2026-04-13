"""
Step 6: Compose final video from all assets using MoviePy.
- Scene clips (animated or Ken Burns)
- Transitions (fade, dissolve, cut)
- Audio (narration + music mix)
- Word-by-word subtitles
- Particle overlay (screen blend)

Usage: python src/compose.py output/001/
"""

import json
import os
import argparse
import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

import PIL.Image
if not hasattr(PIL.Image, "ANTIALIAS"):
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS

from moviepy.editor import (
    VideoFileClip, AudioFileClip, TextClip, CompositeVideoClip,
    concatenate_videoclips, ColorClip, VideoClip,
)


def load_config():
    with open(os.path.join(ROOT, "config.json")) as f:
        return json.load(f)


# ── Transitions ─────────────────────────────────────────────────────────

TRANSITION_DURATION = 0.6


def apply_transition(clip, trans_in, trans_out):
    """Apply fade transitions to a clip."""
    if trans_in == "fade":
        clip = clip.crossfadein(TRANSITION_DURATION)
    if trans_out == "fade":
        clip = clip.crossfadeout(TRANSITION_DURATION)
    if trans_out == "dissolve":
        clip = clip.crossfadeout(TRANSITION_DURATION)
    return clip


def build_scene_clips(script: dict, assets_dir: str, cfg: dict) -> list:
    """Load and prepare scene clips with transitions."""
    scenes = script.get("scenes", [])
    vid_cfg = cfg["video"]
    tw, th, fps = vid_cfg["width"], vid_cfg["height"], vid_cfg["fps"]

    clips = []
    for scene in scenes:
        sid = scene["id"]
        clip_path = scene.get("clip_path")

        if not clip_path or not os.path.exists(clip_path):
            # Fallback: try to find any clip for this scene
            for suffix in ["_anim.mp4", "_kb.mp4"]:
                p = os.path.join(assets_dir, f"scene_{sid:02d}{suffix}")
                if os.path.exists(p):
                    clip_path = p
                    break

        if not clip_path or not os.path.exists(clip_path):
            print(f"  WARNING: No clip for scene {sid}, skipping")
            continue

        clip = VideoFileClip(clip_path).without_audio()
        clip = clip.resize((tw, th)).set_fps(fps)

        # Apply transitions
        trans_in = scene.get("transition_in", "cut")
        trans_out = scene.get("transition_out", "cut")
        clip = apply_transition(clip, trans_in, trans_out)

        clips.append({"clip": clip, "scene": scene})

    return clips


# ── Subtitles (word-by-word highlight) ──────────────────────────────────

def build_subtitle_clips(words_path: str, cfg: dict, total_duration: float) -> list:
    """
    Create word-by-word subtitle clips.
    Each group of words appears, with the current word highlighted in yellow
    and surrounding words in white.
    """
    if not os.path.exists(words_path):
        return []

    with open(words_path, "r", encoding="utf-8") as f:
        words = json.load(f)

    if not words:
        return []

    sub_cfg = cfg["subtitles"]
    font = os.path.join(ROOT, sub_cfg["font"])
    fontsize = sub_cfg["fontsize"]
    color = sub_cfg["color"]
    stroke = sub_cfg["stroke_color"]
    stroke_w = sub_cfg["stroke_width"]
    pos_y = int(sub_cfg["position_y_pct"] * cfg["video"]["height"])
    max_chars = sub_cfg["max_chars_per_line"]

    # Group words into chunks that fit on screen
    chunks = []
    current_chunk = []
    current_len = 0

    for w in words:
        word_len = len(w["word"]) + 1
        if current_len + word_len > max_chars and current_chunk:
            chunks.append(current_chunk)
            current_chunk = []
            current_len = 0
        current_chunk.append(w)
        current_len += word_len

    if current_chunk:
        chunks.append(current_chunk)

    # Create TextClips for each chunk
    subtitle_clips = []
    for chunk in chunks:
        chunk_start = chunk[0]["start"]
        chunk_end = chunk[-1]["end"]
        chunk_text = " ".join(w["word"] for w in chunk)
        duration = chunk_end - chunk_start

        if duration <= 0:
            continue

        try:
            txt_clip = (
                TextClip(
                    chunk_text,
                    font=font,
                    fontsize=fontsize,
                    color=color,
                    stroke_color=stroke,
                    stroke_width=stroke_w,
                    method="caption",
                    size=(cfg["video"]["width"] - 80, None),
                )
                .set_start(chunk_start)
                .set_duration(duration)
                .set_position(("center", pos_y))
            )
            subtitle_clips.append(txt_clip)
        except Exception as e:
            print(f"  Subtitle chunk error: {e}")

    return subtitle_clips


# ── Overlay (particles with screen blend) ───────────────────────────────

def build_overlay(cfg: dict, duration: float) -> VideoClip | None:
    """
    Load particle overlay and prepare for screen blending.
    With black background particles, screen blend = black disappears.
    """
    ov_cfg = cfg.get("overlay", {})
    if not ov_cfg.get("enabled", False):
        return None

    source = os.path.join(ROOT, ov_cfg.get("source", ""))
    if not os.path.exists(source):
        # Try to find any overlay in the overlays folder
        ov_dir = os.path.join(ROOT, "overlays")
        if os.path.isdir(ov_dir):
            files = [f for f in os.listdir(ov_dir) if f.endswith((".mp4", ".webm", ".mov"))]
            if files:
                source = os.path.join(ov_dir, files[0])

    if not os.path.exists(source):
        return None

    tw = cfg["video"]["width"]
    th = cfg["video"]["height"]
    opacity = ov_cfg.get("opacity", 0.25)

    try:
        ov = VideoFileClip(source).without_audio().resize((tw, th))
        # Loop to cover full duration
        if ov.duration < duration:
            loops = int(duration / ov.duration) + 1
            ov = concatenate_videoclips([ov] * loops)
        ov = ov.subclip(0, duration)

        # Screen blend: for black bg particles, we just overlay with opacity
        ov = ov.set_opacity(opacity)
        return ov
    except Exception as e:
        print(f"  Overlay error: {e}")
        return None


# ── Main Composition ────────────────────────────────────────────────────

def compose(project_dir: str):
    cfg = load_config()
    script_path = os.path.join(project_dir, "script.json")
    assets_dir = os.path.join(project_dir, "assets")
    output_path = os.path.join(project_dir, "final.mp4")

    with open(script_path, "r", encoding="utf-8") as f:
        script = json.load(f)

    vid_cfg = cfg["video"]

    # 1. Build scene clips
    print("Loading scene clips...")
    scene_data = build_scene_clips(script, assets_dir, cfg)

    if not scene_data:
        print("ERROR: No scene clips found!")
        return

    # 2. Simple concatenation with fade transitions already applied per-clip
    print("Concatenating scenes...")
    raw_clips = [sd["clip"] for sd in scene_data]
    video = concatenate_videoclips(raw_clips, method="compose")

    # 4. Add audio
    mixed_path = script.get("audio", {}).get("mixed_path",
                 os.path.join(assets_dir, "audio_mixed.mp3"))

    if os.path.exists(mixed_path):
        print("Adding audio...")
        audio = AudioFileClip(mixed_path)

        # Adapt audio to video duration dynamically
        if abs(audio.duration - video.duration) > 2:
            speed_factor = audio.duration / video.duration
            if 0.8 <= speed_factor <= 1.3:
                # Speed up/slow down audio to match video (within reasonable range)
                print(f"  Adjusting audio speed: {speed_factor:.2f}x to match video ({video.duration:.1f}s)")
                audio = audio.fl_time(lambda t: t * speed_factor, apply_to=['audio'])
                audio = audio.set_duration(video.duration)
            else:
                # Too different — just trim to the shorter one
                print(f"  Audio/video mismatch too large ({speed_factor:.2f}x), trimming")

        final_dur = min(video.duration, audio.duration)
        video = video.subclip(0, final_dur)
        audio = audio.subclip(0, final_dur)
        video = video.set_audio(audio)
    else:
        print("  WARNING: No mixed audio found")
        final_dur = video.duration

    # 5. Add subtitles
    words_path = script.get("subtitles_words", os.path.join(assets_dir, "words.json"))
    print("Adding subtitles...")
    sub_clips = build_subtitle_clips(words_path, cfg, final_dur)

    # 6. Add overlay
    print("Adding overlay...")
    overlay = build_overlay(cfg, final_dur)

    # 6b. Add logo watermark (top-right corner, small, semi-transparent)
    logo_path = os.path.join(ROOT, "assets", "logo.png")
    logo_clip = None
    if os.path.exists(logo_path):
        print("Adding logo watermark...")
        try:
            from moviepy.editor import ImageClip
            logo_clip = (
                ImageClip(logo_path)
                .resize(width=120)
                .set_opacity(0.6)
                .set_duration(final_dur)
                .set_position((vid_cfg["width"] - 140, 30))
            )
        except Exception as e:
            print(f"  Logo error: {e}")

    # 7. Composite everything
    layers = [video]
    if overlay:
        layers.append(overlay)
    if logo_clip:
        layers.append(logo_clip)
    if sub_clips:
        layers.extend(sub_clips)

    if len(layers) > 1:
        final = CompositeVideoClip(layers, size=(vid_cfg["width"], vid_cfg["height"]))
    else:
        final = video

    final = final.set_duration(final_dur)

    # 8. Export
    print(f"Exporting to {output_path}...")
    final.write_videofile(
        output_path,
        fps=vid_cfg["fps"],
        codec="libx264",
        audio_codec="aac",
        bitrate=vid_cfg.get("bitrate", "10M"),
        preset="medium",
        threads=4,
    )

    print(f"\nDone! Final video: {output_path}")
    print(f"Duration: {final_dur:.1f}s")
    print(f"Title: {script.get('title', 'N/A')}")


def main():
    parser = argparse.ArgumentParser(description="Compose final video")
    parser.add_argument("project_dir", help="Project output directory")
    args = parser.parse_args()
    compose(args.project_dir)


if __name__ == "__main__":
    main()
