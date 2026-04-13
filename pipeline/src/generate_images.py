"""
Step 2: Generate all images from the script JSON using Gemini API.
Usage: python src/generate_images.py output/001/
"""

import json
import os
import base64
import argparse
import requests
from uuid import uuid4

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_config():
    with open(os.path.join(ROOT, "config.json")) as f:
        return json.load(f)


def generate_image(prompt: str, cfg: dict, output_path: str) -> str | None:
    img_cfg = cfg["images"]
    api_key = img_cfg.get("api_key", "") or os.environ.get("GEMINI_API_KEY", "")
    base_url = img_cfg["api_base_url"].rstrip("/")
    model = img_cfg["model"]
    aspect = img_cfg["aspect_ratio"]

    endpoint = f"{base_url}/models/{model}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "imageConfig": {"aspectRatio": aspect},
        },
    }

    try:
        resp = requests.post(
            endpoint,
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            json=payload,
            timeout=300,
        )
        resp.raise_for_status()
        body = resp.json()

        for candidate in body.get("candidates", []):
            for part in candidate.get("content", {}).get("parts", []):
                inline = part.get("inlineData") or part.get("inline_data")
                if not inline:
                    continue
                data = inline.get("data")
                mime = inline.get("mimeType") or inline.get("mime_type", "")
                if data and str(mime).startswith("image/"):
                    with open(output_path, "wb") as f:
                        f.write(base64.b64decode(data))
                    return output_path

        print(f"  WARNING: No image returned for prompt")
        return None
    except Exception as e:
        print(f"  ERROR: {e}")
        return None


def main():
    parser = argparse.ArgumentParser(description="Generate images from script")
    parser.add_argument("project_dir", help="Project output directory")
    args = parser.parse_args()

    cfg = load_config()
    script_path = os.path.join(args.project_dir, "script.json")
    assets_dir = os.path.join(args.project_dir, "assets")
    os.makedirs(assets_dir, exist_ok=True)

    with open(script_path, "r", encoding="utf-8") as f:
        script = json.load(f)

    scenes = script.get("scenes", [])
    print(f"Generating {len(scenes)} images...")

    for scene in scenes:
        sid = scene["id"]
        prompt = scene["prompt_image"]
        img_path = os.path.join(assets_dir, f"scene_{sid:02d}.png")

        if os.path.exists(img_path):
            print(f"  Scene {sid}: already exists, skipping")
            continue

        print(f"  Scene {sid}: {prompt[:60]}...")
        result = generate_image(prompt, cfg, img_path)
        if result:
            print(f"  Scene {sid}: OK -> {img_path}")
            scene["image_path"] = img_path
        else:
            print(f"  Scene {sid}: FAILED")

    # Update script with image paths
    with open(script_path, "w", encoding="utf-8") as f:
        json.dump(script, f, indent=2, ensure_ascii=False)

    print(f"Done. Images in {assets_dir}")


if __name__ == "__main__":
    main()
