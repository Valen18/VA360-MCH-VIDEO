"""
Animate images using Kie.ai Wan 2.2 Turbo API.
Replaces local Wan 2.1 for faster, more reliable animation.

API: https://api.kie.ai/api/v1/jobs/createTask
Poll: https://api.kie.ai/api/v1/jobs/recordInfo?taskId={taskId}
"""

import json
import os
import time
import base64
import argparse
import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

KIE_API_BASE = "https://api.kie.ai/api/v1"
KIE_MODEL = "wan/2-2-a14b-image-to-video-turbo"


def load_config():
    with open(os.path.join(ROOT, "config.json")) as f:
        return json.load(f)


def upload_image_to_host(image_path: str) -> str | None:
    """Upload image to a temporary hosting service and return public URL."""
    # tmpfiles.org — reliable, no auth needed
    try:
        with open(image_path, "rb") as f:
            resp = requests.post(
                "https://tmpfiles.org/api/v1/upload",
                files={"file": f},
                timeout=30,
            )
        if resp.status_code == 200:
            url = resp.json().get("data", {}).get("url", "")
            # Convert to direct download URL
            url = url.replace("tmpfiles.org/", "tmpfiles.org/dl/")
            return url
    except Exception as e:
        print(f"    tmpfiles upload failed: {e}", flush=True)

    return None


def animate_scene_kie(image_path: str, prompt: str, output_path: str,
                      api_key: str, resolution: str = "480p") -> bool:
    """
    Animate a single image using Kie.ai Wan 2.2 Turbo API.

    1. Upload image to public URL
    2. Submit to Kie API
    3. Poll until complete
    4. Download result video
    """
    # Step 1: Upload image
    print(f"    Uploading image...", flush=True)
    image_url = upload_image_to_host(image_path)
    if not image_url:
        print(f"    Failed to upload image", flush=True)
        return False
    print(f"    Image URL: {image_url[:60]}...", flush=True)

    # Step 2: Submit task
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": KIE_MODEL,
        "input": {
            "image_url": image_url,
            "prompt": prompt,
            "resolution": resolution,
            "enable_prompt_expansion": False,
            "seed": 0,
            "acceleration": "none",
            "nsfw_checker": False,
        },
    }

    try:
        resp = requests.post(
            f"{KIE_API_BASE}/jobs/createTask",
            headers=headers,
            json=payload,
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("code") != 200:
            print(f"    API error: {data.get('msg')}", flush=True)
            return False
        task_id = data["data"]["taskId"]
        print(f"    Task created: {task_id}", flush=True)
    except Exception as e:
        print(f"    API submit error: {e}", flush=True)
        return False

    # Step 3: Poll until complete (max 5 minutes)
    for attempt in range(60):
        time.sleep(5)
        try:
            poll_resp = requests.get(
                f"{KIE_API_BASE}/jobs/recordInfo?taskId={task_id}",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=15,
            )
            poll_data = poll_resp.json().get("data", {})
            state = poll_data.get("state", "unknown")

            if state == "success":
                result_json = poll_data.get("resultJson", "")
                if isinstance(result_json, str):
                    result = json.loads(result_json)
                else:
                    result = result_json

                video_url = result.get("video_url") or result.get("url") or result.get("output_url")
                if not video_url:
                    # Try to find URL in nested structure
                    for key in result:
                        if isinstance(result[key], str) and result[key].startswith("http"):
                            video_url = result[key]
                            break

                if video_url:
                    # Step 4: Download video
                    print(f"    Downloading video...", flush=True)
                    vid_resp = requests.get(video_url, timeout=60)
                    with open(output_path, "wb") as f:
                        f.write(vid_resp.content)
                    print(f"    Saved: {output_path} ({len(vid_resp.content) // 1024}KB)", flush=True)
                    return True
                else:
                    print(f"    No video URL in result: {result}", flush=True)
                    return False

            elif state == "fail":
                msg = poll_data.get("failMsg", "unknown error")
                print(f"    Task failed: {msg}", flush=True)
                return False

            elif attempt % 6 == 0:
                cost = poll_data.get("costTime", "?")
                print(f"    Waiting... state={state} ({cost}s)", flush=True)

        except Exception as e:
            if attempt % 10 == 0:
                print(f"    Poll error: {e}", flush=True)

    print(f"    Timeout (5 min)", flush=True)
    return False


def main():
    parser = argparse.ArgumentParser(description="Animate images with Kie.ai API")
    parser.add_argument("project_dir", help="Project output directory")
    parser.add_argument("--api-key", default=None, help="Kie.ai API key")
    args = parser.parse_args()

    cfg = load_config()
    script_path = os.path.join(args.project_dir, "script.json")
    assets_dir = os.path.join(args.project_dir, "assets")

    api_key = args.api_key or os.environ.get("KIE_API_KEY", "")
    if not api_key:
        print("No Kie.ai API key. Skipping animation.", flush=True)
        return

    with open(script_path, "r", encoding="utf-8") as f:
        script = json.load(f)

    animated_scenes = [s for s in script.get("scenes", []) if s.get("type") == "animated"]
    print(f"Animating {len(animated_scenes)} scenes with Kie.ai Wan 2.2 Turbo...", flush=True)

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

        motion = scene.get("animation", {}).get("motion_description",
                 "slow cinematic camera movement")
        prompt = f"The camera slowly moves. {motion}. Cinematic dark atmosphere."

        print(f"  Scene {sid}: animating with Kie.ai...", flush=True)
        success = animate_scene_kie(img_path, prompt, clip_path, api_key, "480p")

        if success:
            scene["clip_path"] = clip_path
            print(f"  Scene {sid}: OK", flush=True)
        else:
            print(f"  Scene {sid}: failed, falling back to Ken Burns", flush=True)
            scene["type"] = "static_kenburns"
            scene["animation"] = {
                "method": "kenburns",
                "direction": "zoom_in_slow",
                "intensity": 0.1,
            }

    with open(script_path, "w", encoding="utf-8") as f:
        json.dump(script, f, indent=2, ensure_ascii=False)

    print("Kie.ai animation complete.", flush=True)


if __name__ == "__main__":
    main()
