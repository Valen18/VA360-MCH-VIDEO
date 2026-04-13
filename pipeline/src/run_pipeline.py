"""
Full pipeline orchestrator — runs all steps sequentially.
Usage: python src/run_pipeline.py "Your topic here"
       python src/run_pipeline.py "Your topic here" --skip-animation
"""

import os
import sys
import io
import argparse
import datetime
import re
import time

# Fix Windows encoding
if sys.stdout.encoding and sys.stdout.encoding.lower() not in ("utf-8", "utf8"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))


def main():
    parser = argparse.ArgumentParser(description="MoneyMachine — Full Pipeline")
    parser.add_argument("topic", help="Video topic")
    parser.add_argument("--skip-animation", action="store_true",
                        help="Skip Wan 2.2 animation (use Ken Burns for all)")
    parser.add_argument("--output", default=None, help="Output directory override")
    args = parser.parse_args()

    # Create output directory
    if args.output:
        project_dir = args.output
    else:
        date_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_topic = re.sub(r"[^\w]", "_", args.topic)[:30]
        project_dir = os.path.join(ROOT, "output", f"{date_str}_{safe_topic}")

    os.makedirs(os.path.join(project_dir, "assets"), exist_ok=True)

    start_time = time.time()
    print("=" * 60)
    print("  DARK MOTIVE LAB — Video Generation Pipeline")
    print(f"  Topic: {args.topic}")
    print(f"  Output: {project_dir}")
    print(f"  Animation: {'Ken Burns only' if args.skip_animation else 'Wan 2.2 + Ken Burns'}")
    print("=" * 60)

    # Step 1: Generate script
    print("\n[1/6] Generating script...")
    from generate_script import generate_script, load_config
    import json

    cfg = load_config()
    script = generate_script(args.topic, cfg)

    if args.skip_animation:
        for scene in script.get("scenes", []):
            if scene.get("type") == "animated":
                scene["type"] = "static_kenburns"
                scene["animation"] = {
                    "method": "kenburns",
                    "direction": "zoom_in_slow",
                    "intensity": 0.12
                }

    script_path = os.path.join(project_dir, "script.json")
    with open(script_path, "w", encoding="utf-8") as f:
        json.dump(script, f, indent=2, ensure_ascii=False)
    print(f"  Script: {len(script.get('scenes', []))} scenes")

    # Step 2: Generate images (uses Gemini API, no GPU)
    print("\n[2/6] Generating images...")
    from generate_images import main as gen_images_main
    sys.argv = ["", project_dir]
    gen_images_main()

    # Step 3: Ken Burns for ALL scenes first (instant, no GPU)
    print("\n[3/6] Generating Ken Burns clips...")
    from generate_kenburns import main as gen_kb_main
    sys.argv = ["", project_dir]
    gen_kb_main()

    # Step 4: Audio (uses Edge TTS API, no GPU)
    print("\n[4/6] Generating audio...")
    from generate_audio import main as gen_audio_main
    sys.argv = ["", project_dir]
    gen_audio_main()

    # Step 5: Subtitles (uses Whisper CUDA — quick, ~5s)
    print("\n[5/6] Generating subtitles...")
    from generate_subtitles import main as gen_subs_main
    sys.argv = ["", project_dir]
    gen_subs_main()

    # Step 5b: Animation (Kie.ai API or local Wan)
    if not args.skip_animation:
        with open(os.path.join(project_dir, "script.json"), "r", encoding="utf-8") as f:
            script = json.load(f)
        animated = [s for s in script.get("scenes", []) if s.get("type") == "animated"]
        if animated:
            kie_key = os.environ.get("KIE_API_KEY", "")
            if kie_key:
                # Use Kie.ai API (fast, reliable, no GPU needed)
                print(f"\n[5b/6] Animating {len(animated)} scenes with Kie.ai API...")
                from animate_kie import main as gen_kie_main
                sys.argv = ["", project_dir, "--api-key", kie_key]
                gen_kie_main()
            else:
                # Fallback: local Wan 2.1 (slow, needs GPU)
                print(f"\n[5b/6] Animating {len(animated)} scenes with Wan 2.1 local (no KIE_API_KEY set)...")
                from generate_video import main as gen_video_main
                sys.argv = ["", project_dir]
                gen_video_main()

            # Re-run Ken Burns for any scenes that fell back from animated
            print("  Re-checking Ken Burns fallbacks...")
            sys.argv = ["", project_dir]
            gen_kb_main()

    # Step 6: Compose final video
    print("\n[6/6] Composing final video...")
    from compose import compose
    compose(project_dir)

    elapsed = time.time() - start_time
    minutes = int(elapsed // 60)
    seconds = int(elapsed % 60)

    print("\n" + "=" * 60)
    print("  PIPELINE COMPLETE")
    print(f"  Time: {minutes}m {seconds}s")
    print(f"  Output: {os.path.join(project_dir, 'final.mp4')}")
    print("=" * 60)


if __name__ == "__main__":
    main()
