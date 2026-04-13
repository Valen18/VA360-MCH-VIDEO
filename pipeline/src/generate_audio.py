"""
Step 4: Generate TTS narration with Edge TTS (SSML dark) + music mix.
Usage: python src/generate_audio.py output/001/
"""

import json
import os
import re
import asyncio
import argparse
import random
import edge_tts

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

import PIL.Image
if not hasattr(PIL.Image, "ANTIALIAS"):
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS

from moviepy.editor import AudioFileClip, CompositeAudioClip, concatenate_audioclips
import moviepy.audio.fx.all as afx


def load_config():
    with open(os.path.join(ROOT, "config.json")) as f:
        return json.load(f)


def generate_narration(narration_text: str, cfg: dict, output_path: str):
    """
    Generate TTS narration using Edge TTS.
    Single pass with consistent rate/pitch for predictable duration.
    """
    tts_cfg = cfg["tts"]
    voice = tts_cfg["voice"]
    rate = tts_cfg.get("rate", "-8%")
    pitch = tts_cfg.get("pitch", "-4Hz")

    async def _gen():
        comm = edge_tts.Communicate(narration_text, voice, rate=rate, pitch=pitch)
        await comm.save(output_path)

    asyncio.run(_gen())


def find_music(style: str, cfg: dict) -> str | None:
    """Find a random music file matching the style."""
    music_dir = os.path.join(ROOT, cfg["music"]["directory"])

    # Try style-specific folder
    style_dir = os.path.join(music_dir, style)
    if os.path.isdir(style_dir):
        files = [f for f in os.listdir(style_dir)
                 if f.lower().endswith((".mp3", ".wav", ".ogg", ".m4a"))]
        if files:
            return os.path.join(style_dir, random.choice(files))

    # Fallback: any file in music dir
    if os.path.isdir(music_dir):
        files = [f for f in os.listdir(music_dir)
                 if f.lower().endswith((".mp3", ".wav", ".ogg", ".m4a"))]
        if files:
            return os.path.join(music_dir, random.choice(files))

    return None


def mix_audio(narration_path: str, music_path: str | None,
              music_volume: float, output_path: str):
    """Mix narration with background music."""
    narr = AudioFileClip(narration_path)

    if music_path and os.path.exists(music_path):
        bg = AudioFileClip(music_path)
        # Loop music if shorter than narration
        if bg.duration < narr.duration:
            loops = int(narr.duration / bg.duration) + 1
            bg = concatenate_audioclips([bg] * loops)
        bg = bg.subclip(0, narr.duration)
        bg = bg.fx(afx.volumex, music_volume)

        mixed = CompositeAudioClip([narr, bg])
    else:
        mixed = narr

    mixed.write_audiofile(output_path, fps=44100, logger=None)
    return narr.duration


def main():
    parser = argparse.ArgumentParser(description="Generate audio (TTS + music)")
    parser.add_argument("project_dir", help="Project output directory")
    args = parser.parse_args()

    cfg = load_config()
    script_path = os.path.join(args.project_dir, "script.json")
    assets_dir = os.path.join(args.project_dir, "assets")

    with open(script_path, "r", encoding="utf-8") as f:
        script = json.load(f)

    audio_cfg = script.get("audio", {})
    narration_text = audio_cfg.get("narration_text", "")
    music_style = audio_cfg.get("music_style", "dark_ambient")
    music_volume = audio_cfg.get("music_volume", cfg["music"]["default_volume"])

    narr_path = os.path.join(assets_dir, "narration.mp3")
    mixed_path = os.path.join(assets_dir, "audio_mixed.mp3")

    # Generate narration
    print(f"Generating narration ({len(narration_text)} chars)...")
    generate_narration(narration_text, cfg, narr_path)
    print(f"  Narration saved: {narr_path}")

    # Find music
    music_path = find_music(music_style, cfg)
    if music_path:
        print(f"  Music: {music_path} (volume: {music_volume})")
    else:
        print(f"  No music found for style '{music_style}'")

    # Mix
    print("Mixing audio...")
    duration = mix_audio(narr_path, music_path, music_volume, mixed_path)
    print(f"  Mixed audio saved: {mixed_path} ({duration:.1f}s)")

    # Update script with audio info
    script["audio"]["narration_path"] = narr_path
    script["audio"]["mixed_path"] = mixed_path
    script["audio"]["actual_duration"] = duration

    with open(script_path, "w", encoding="utf-8") as f:
        json.dump(script, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()
