"""
Step 3b: Generate Ken Burns clips from static images using MoviePy.
Usage: python src/generate_kenburns.py output/001/
"""

import json
import os
import argparse
import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Fix Pillow 10+ compatibility
import PIL.Image
if not hasattr(PIL.Image, "ANTIALIAS"):
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS

from moviepy.editor import ImageClip, VideoClip


def load_config():
    with open(os.path.join(ROOT, "config.json")) as f:
        return json.load(f)


def kenburns_clip(image_path: str, duration: float, direction: str = "zoom_in_slow",
                  intensity: float = 0.08, fps: int = 30,
                  target_w: int = 1080, target_h: int = 1920) -> VideoClip:
    """
    Create a Ken Burns effect clip from a static image using MoviePy.

    Directions:
        zoom_in_slow  - starts wide, ends tight
        zoom_out_slow - starts tight, ends wide
        pan_left      - pans from right to left
        pan_right     - pans from left to right
        pan_up        - pans from bottom to top
    """
    img = Image.open(image_path).convert("RGB")

    # Upscale image to have room for panning/zooming
    scale_factor = 1.3
    base_w = int(target_w * scale_factor)
    base_h = int(target_h * scale_factor)
    img_resized = img.resize((base_w, base_h), Image.LANCZOS)
    img_array = np.array(img_resized)

    def make_frame(t):
        progress = t / duration if duration > 0 else 0

        if direction == "zoom_in_slow":
            # Start with full view, zoom into center
            zoom = 1.0 + progress * intensity * 3
            crop_w = int(base_w / zoom)
            crop_h = int(base_h / zoom)
            x = (base_w - crop_w) // 2
            y = (base_h - crop_h) // 2

        elif direction == "zoom_out_slow":
            # Start zoomed in, pull out
            zoom = 1.0 + (1.0 - progress) * intensity * 3
            crop_w = int(base_w / zoom)
            crop_h = int(base_h / zoom)
            x = (base_w - crop_w) // 2
            y = (base_h - crop_h) // 2

        elif direction == "pan_left":
            crop_w = target_w
            crop_h = target_h
            max_pan = base_w - target_w
            x = int(max_pan * (1.0 - progress))
            y = (base_h - target_h) // 2

        elif direction == "pan_right":
            crop_w = target_w
            crop_h = target_h
            max_pan = base_w - target_w
            x = int(max_pan * progress)
            y = (base_h - target_h) // 2

        elif direction == "pan_up":
            crop_w = target_w
            crop_h = target_h
            max_pan = base_h - target_h
            x = (base_w - target_w) // 2
            y = int(max_pan * (1.0 - progress))

        elif direction == "pan_down":
            crop_w = target_w
            crop_h = target_h
            max_pan = base_h - target_h
            x = (base_w - target_w) // 2
            y = int(max_pan * progress)

        elif direction == "zoom_in_fast":
            zoom = 1.0 + progress * intensity * 5
            crop_w = int(base_w / zoom)
            crop_h = int(base_h / zoom)
            x = (base_w - crop_w) // 2
            y = (base_h - crop_h) // 2

        elif direction == "zoom_out_fast":
            zoom = 1.0 + (1.0 - progress) * intensity * 5
            crop_w = int(base_w / zoom)
            crop_h = int(base_h / zoom)
            x = (base_w - crop_w) // 2
            y = (base_h - crop_h) // 2

        else:
            # Default: subtle zoom in
            zoom = 1.0 + progress * 0.15
            crop_w = int(base_w / zoom)
            crop_h = int(base_h / zoom)
            x = (base_w - crop_w) // 2
            y = (base_h - crop_h) // 2

        # Clamp
        x = max(0, min(x, base_w - crop_w))
        y = max(0, min(y, base_h - crop_h))
        crop_w = max(1, crop_w)
        crop_h = max(1, crop_h)

        cropped = img_array[y:y+crop_h, x:x+crop_w]

        # Resize to target
        pil_crop = Image.fromarray(cropped).resize((target_w, target_h), Image.LANCZOS)
        return np.array(pil_crop)

    clip = VideoClip(make_frame, duration=duration).set_fps(fps)
    return clip


def main():
    parser = argparse.ArgumentParser(description="Generate Ken Burns clips")
    parser.add_argument("project_dir", help="Project output directory")
    args = parser.parse_args()

    cfg = load_config()
    script_path = os.path.join(args.project_dir, "script.json")
    assets_dir = os.path.join(args.project_dir, "assets")

    with open(script_path, "r", encoding="utf-8") as f:
        script = json.load(f)

    vid_cfg = cfg["video"]
    fps = vid_cfg["fps"]
    tw = vid_cfg["width"]
    th = vid_cfg["height"]

    for scene in script.get("scenes", []):
        if scene.get("type") != "static_kenburns":
            continue

        sid = scene["id"]
        img_path = os.path.join(assets_dir, f"scene_{sid:02d}.png")
        clip_path = os.path.join(assets_dir, f"scene_{sid:02d}_kb.mp4")

        if not os.path.exists(img_path):
            print(f"  Scene {sid}: image not found, skipping")
            continue

        if os.path.exists(clip_path):
            print(f"  Scene {sid}: Ken Burns clip already exists, skipping")
            scene["clip_path"] = clip_path
            continue

        duration = scene.get("end_sec", 10) - scene.get("start_sec", 0)
        anim = scene.get("animation", {})
        direction = anim.get("direction", "zoom_in_slow")
        intensity = anim.get("intensity", 0.08)

        print(f"  Scene {sid}: Ken Burns ({direction}, {duration}s)...")
        clip = kenburns_clip(img_path, duration, direction, intensity, fps, tw, th)
        clip.write_videofile(clip_path, fps=fps, codec="libx264", audio=False,
                             preset="fast", threads=2, logger=None)
        scene["clip_path"] = clip_path
        print(f"  Scene {sid}: OK -> {clip_path}")

    # Update script
    with open(script_path, "w", encoding="utf-8") as f:
        json.dump(script, f, indent=2, ensure_ascii=False)

    print("Ken Burns generation complete.")


if __name__ == "__main__":
    main()
