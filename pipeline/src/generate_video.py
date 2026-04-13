"""
Step 3a: Animate images with Wan 2.1 I2V (only scenes marked as 'animated').
Usage: python src/generate_video.py output/001/

Uses WanGP with Wan 2.1 Image-to-Video 14B.
Key: image_prompt_type='S' to use the start image as reference.
Falls back to Ken Burns if animation fails.
"""

import json
import os
import argparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_config():
    with open(os.path.join(ROOT, "config.json")) as f:
        return json.load(f)


def stop_ollama():
    """Stop Ollama completely to free ALL GPU VRAM for Wan 2.1."""
    import subprocess
    try:
        # Kill the LLM runner process (holds VRAM)
        subprocess.run(["taskkill", "/F", "/IM", "ollama_llama_server.exe"],
                       capture_output=True, timeout=10)
        # Also kill the main ollama process to ensure full VRAM release
        subprocess.run(["taskkill", "/F", "/IM", "ollama.exe"],
                       capture_output=True, timeout=10)
        subprocess.run(["taskkill", "/F", "/IM", "ollama app.exe"],
                       capture_output=True, timeout=10)
        print("    Stopped Ollama completely to free VRAM", flush=True)
        import time
        time.sleep(5)  # Wait for VRAM to fully release
    except Exception:
        pass


def start_ollama():
    """Restart Ollama after animation. Retries until it responds."""
    import time
    import urllib.request

    for attempt in range(3):
        # Use os.system with start /b to launch detached on Windows
        os.system('start "" /b ollama serve')

        # Wait and verify Ollama is responding
        for _ in range(15):
            time.sleep(2)
            try:
                urllib.request.urlopen("http://127.0.0.1:11434/", timeout=3)
                print(f"    Ollama restarted OK (attempt {attempt+1})", flush=True)
                return
            except Exception:
                pass

    print("    WARNING: Could not restart Ollama after 3 attempts", flush=True)


def animate_with_wan(image_path: str, motion_prompt: str,
                     clip_path: str, cfg: dict) -> bool:
    """
    Animate a single image using WanGP Wan 2.1 I2V.
    Runs as subprocess with WanGP's own venv.
    """
    import subprocess as sp
    import tempfile

    wan_root = os.path.abspath(os.path.join(ROOT, cfg["animation"]["wan2gp_root"]))
    wan_python = os.path.join(wan_root, "venv", "Scripts", "python.exe")
    output_dir = os.path.dirname(clip_path)

    script_content = f'''
import sys, os, shutil
sys.path.insert(0, r"{wan_root}")
from pathlib import Path
from shared.api import init
from wgp import _load_task_attachments

session = init(
    root=Path(r"{wan_root}"),
    output_dir=Path(r"{output_dir}"),
    cli_args=["--attention", "sdpa", "--profile", "4", "--fp16"],
    console_output=True,
)

settings = {{
    "model_type": "i2v",
    "prompt": {repr(motion_prompt)},
    "image_start": r"{os.path.abspath(image_path)}",
    "image_prompt_type": "S",
    "resolution": "480x832",
    "num_inference_steps": 14,
    "video_length": 49,
    "force_fps": "16",
    "seed": -1,
}}

_load_task_attachments(settings, os.getcwd())
print(f"WAN: image loaded, submitting...", flush=True)

job = session.submit_task(settings)
for event in job.events.iter(timeout=1.0):
    if event.kind == "progress":
        p = event.data
        step = f"{{p.current_step}}/{{p.total_steps}}" if p.current_step else ""
        print(f"WAN: [{{p.progress}}%] {{p.phase}} {{step}}", flush=True)

result = job.result()
if result.success and result.generated_files:
    src = result.generated_files[0]
    dst = r"{clip_path}"
    if src != dst:
        shutil.copy2(src, dst)
    print(f"WAN: SUCCESS {{dst}}")
else:
    errors = [e.message for e in result.errors]
    print(f"WAN: FAILED {{errors}}")
    sys.exit(1)
'''

    try:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as f:
            f.write(script_content)
            script_path = f.name

        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"

        result = sp.run(
            [wan_python, script_path],
            cwd=wan_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=1200,  # 20 min max per clip
        )

        os.unlink(script_path)

        for line in result.stdout.splitlines():
            if line.strip():
                print(f"    {line.strip()}", flush=True)

        if result.returncode == 0 and os.path.exists(clip_path):
            return True
        else:
            if result.stderr:
                print(f"    stderr: {result.stderr[:300]}", flush=True)
            return False

    except sp.TimeoutExpired:
        print(f"    Wan timeout (40 min)", flush=True)
        return False
    except Exception as e:
        print(f"    Wan error: {e}", flush=True)
        return False


def main():
    parser = argparse.ArgumentParser(description="Animate images with Wan 2.1 I2V")
    parser.add_argument("project_dir", help="Project output directory")
    args = parser.parse_args()

    cfg = load_config()
    script_path = os.path.join(args.project_dir, "script.json")
    assets_dir = os.path.join(args.project_dir, "assets")

    with open(script_path, "r", encoding="utf-8") as f:
        script = json.load(f)

    animated_scenes = [s for s in script.get("scenes", []) if s.get("type") == "animated"]
    print(f"Animating {len(animated_scenes)} scenes with Wan 2.1 I2V...", flush=True)

    if not animated_scenes:
        return

    # GPU lock: simple PID file (no filelock — causes Windows lock issues)
    lock_path = os.path.join(ROOT, ".wan_running.pid")

    # Check if another Wan is running
    import time as _wtime
    for _ in range(60):  # Wait up to 30 min
        if os.path.exists(lock_path):
            try:
                pid = int(open(lock_path).read().strip())
                # Check if PID is alive
                import subprocess as _chk
                result = _chk.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True, timeout=5)
                if str(pid) in result.stdout:
                    print(f"  Wan running (PID {pid}), waiting 30s...", flush=True)
                    _wtime.sleep(30)
                    continue
            except Exception:
                pass
            # PID file stale, remove it
            try:
                os.remove(lock_path)
            except Exception:
                pass
        break

    # Write our PID
    with open(lock_path, "w") as f:
        f.write(str(os.getpid()))
    print(f"  GPU lock acquired (PID {os.getpid()})", flush=True)

    # Free GPU: stop Ollama completely before loading Wan
    stop_ollama()

    # Verify VRAM is free
    import subprocess as _sp
    try:
        result = _sp.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                         capture_output=True, text=True, timeout=10)
        vram_used = int(result.stdout.strip())
        print(f"  VRAM after stopping Ollama: {vram_used}MB", flush=True)
        if vram_used > 4000:
            print(f"  VRAM still high, waiting 10s...", flush=True)
            import time
            time.sleep(10)
    except Exception:
        pass

    for scene in animated_scenes:
        sid = scene["id"]
        img_path = os.path.join(assets_dir, f"scene_{sid:02d}.png")
        clip_path = os.path.join(assets_dir, f"scene_{sid:02d}_anim.mp4")

        if not os.path.exists(img_path):
            print(f"  Scene {sid}: image not found, skipping", flush=True)
            continue

        if os.path.exists(clip_path):
            print(f"  Scene {sid}: animated clip exists, skipping", flush=True)
            scene["clip_path"] = clip_path
            continue

        # Build a short action prompt from the scene's motion description
        motion = scene.get("animation", {}).get("motion_description",
                 "slow cinematic zoom with subtle movement")
        prompt = f"The camera slowly moves. {motion}. Cinematic dark atmosphere."

        print(f"  Scene {sid}: animating with Wan 2.1 I2V...", flush=True)
        success = animate_with_wan(img_path, prompt, clip_path, cfg)

        if success:
            scene["clip_path"] = clip_path
            print(f"  Scene {sid}: OK", flush=True)
        else:
            print(f"  Scene {sid}: failed, falling back to Ken Burns", flush=True)
            scene["type"] = "static_kenburns"
            scene["animation"] = {
                "method": "kenburns",
                "direction": "zoom_in_slow",
                "intensity": 0.1
            }

    # Release GPU lock — scheduler will restart Ollama via ensure_ollama_running()
    try:
        os.remove(lock_path)
        print(f"  GPU lock released. Scheduler will restart Ollama.", flush=True)
    except Exception:
        pass

    # Update script
    with open(script_path, "w", encoding="utf-8") as f:
        json.dump(script, f, indent=2, ensure_ascii=False)

    print("Animation complete.", flush=True)


if __name__ == "__main__":
    main()
