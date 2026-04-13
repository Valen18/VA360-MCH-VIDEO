"""
Step 1: Generate structured JSON script from a topic using Ollama LLM.
Usage: python src/generate_script.py "topic text" --output output/001/
"""

import json
import re
import argparse
import os
import ollama

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def load_config():
    with open(os.path.join(ROOT, "config.json")) as f:
        return json.load(f)

def llm(prompt: str, cfg: dict) -> str:
    client = ollama.Client(host=cfg["llm"]["ollama_base_url"])
    resp = client.chat(
        model=cfg["llm"]["model"],
        messages=[{"role": "user", "content": prompt}],
    )
    return resp["message"]["content"].strip()


def generate_script(topic: str, cfg: dict) -> dict:
    niche = cfg["niche"]
    lang = cfg["language"]
    duration = cfg["video"]["duration_target"]
    custom_system = cfg.get("llm", {}).get("system_prompt", "")

    system_context = custom_system if custom_system else f"You are a scriptwriter for a YouTube Shorts channel about {niche}."

    prompt = f"""{system_context}
Generate a structured JSON script for a short video about this topic: "{topic}"

Requirements:
- Language: {lang}
- Target duration: {duration} seconds
- 8-12 scenes total (MORE scenes, SHORTER duration each)
- CRITICAL PACING RULES:
  * Scenes 1-3 (THE HOOK, first 6 seconds): 2-3 seconds each, RAPID cuts, grab attention instantly
  * Scenes 4-8 (THE BODY): 3-5 seconds each, mix of fast and medium pacing
  * Scenes 9-12 (THE CLOSE): 3-4 seconds each, building to a punchy ending
- NEVER make a scene longer than 6 seconds
- The narration must be punchy, dramatic, hook the viewer in the FIRST sentence
- NO greetings, NO "welcome to", straight into the most shocking fact
- First scene = the most visually striking, attention-grabbing moment
- Last scene = cliffhanger or thought-provoking statement

For each scene, decide the type:
- "animated" = AI video animation (use for: opening hook scene 1, key dramatic moment, closing)
- "static_kenburns" = Ken Burns zoom/pan (use for everything else)
- Maximum 30% of scenes should be "animated" (2-3 out of 10)

For animated scenes, "motion_description" = SHORT camera action (5-10 words).
Examples: "Slow zoom into the subject's eyes", "Camera pulls back revealing darkness", "Particles drift upward"

Ken Burns directions: "zoom_in_slow", "zoom_in_fast", "zoom_out_slow", "zoom_out_fast", "pan_left", "pan_right", "pan_up", "pan_down"
- VARY the directions! Don't use the same one twice in a row
- Use "zoom_in_fast" for hook scenes (intensity 0.15)
- Use slower movements for body scenes (intensity 0.06-0.10)

Transitions between scenes:
- "cut" = instant (use for fast-paced hook sections)
- "fade" = fade through black (use for dramatic pauses)
- "dissolve" = crossfade (use sparingly for smooth transitions)
- The hook section (scenes 1-3) should ALL use "cut" transitions for maximum impact

Return ONLY valid JSON, no markdown, no explanation. Follow this exact structure:
{{
  "title": "Short catchy title under 80 chars with hashtags",
  "description": "YouTube description, 2-3 sentences",
  "duration_seconds": {duration},
  "audio": {{
    "narration_text": "Full narration text, all scenes combined. Short punchy sentences. Use ... for pauses.",
    "music_style": "dark_ambient",
    "music_volume": 0.25
  }},
  "scenes": [
    {{
      "id": 1,
      "start_sec": 0,
      "end_sec": 3,
      "type": "animated",
      "prompt_image": "Extreme close-up, dark atmospheric, high contrast, cinematic",
      "animation": {{
        "method": "video_ai",
        "motion_description": "Slow zoom into the subject's face"
      }},
      "narration_segment": "Hook sentence that grabs attention",
      "transition_in": "cut",
      "transition_out": "cut"
    }},
    {{
      "id": 2,
      "start_sec": 3,
      "end_sec": 5,
      "type": "static_kenburns",
      "prompt_image": "Different angle, wide shot, dramatic lighting",
      "animation": {{
        "method": "kenburns",
        "direction": "zoom_in_fast",
        "intensity": 0.15
      }},
      "narration_segment": "Second hook sentence",
      "transition_in": "cut",
      "transition_out": "cut"
    }},
    {{
      "id": 3,
      "start_sec": 5,
      "end_sec": 9,
      "type": "static_kenburns",
      "prompt_image": "Body scene image",
      "animation": {{
        "method": "kenburns",
        "direction": "pan_left",
        "intensity": 0.08
      }},
      "narration_segment": "Body content",
      "transition_in": "cut",
      "transition_out": "dissolve"
    }}
  ]
}}"""

    raw = llm(prompt, cfg)
    # Clean markdown fences if present
    raw = re.sub(r"^```json\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)

    # Try to extract JSON
    try:
        script = json.loads(raw)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if match:
            script = json.loads(match.group())
        else:
            raise ValueError(f"LLM did not return valid JSON:\n{raw[:500]}")

    # Ensure at least 2-3 scenes are animated (LLM often ignores this)
    scenes = script.get("scenes", [])
    animated_count = sum(1 for s in scenes if s.get("type") == "animated")

    if animated_count == 0 and len(scenes) >= 3:
        # Force scene 1 (hook), middle, and last to be animated
        to_animate = [0, len(scenes) // 2, len(scenes) - 1]
        for idx in to_animate:
            s = scenes[idx]
            s["type"] = "animated"
            s["animation"] = {
                "method": "video_ai",
                "motion_description": "Slow cinematic camera movement with subtle shifts"
            }
        animated_count = len(to_animate)
    elif animated_count < 2 and len(scenes) >= 4:
        # Ensure at least 2 animated
        for idx in [0, len(scenes) - 1]:
            s = scenes[idx]
            if s.get("type") != "animated":
                s["type"] = "animated"
                s["animation"] = {
                    "method": "video_ai",
                    "motion_description": "Slow cinematic camera movement"
                }
                animated_count += 1
                if animated_count >= 2:
                    break

    # Cap at 40% max
    if animated_count > len(scenes) * 0.5:
        for s in scenes[1:-1]:
            if s.get("type") == "animated" and animated_count > len(scenes) * 0.4:
                s["type"] = "static_kenburns"
                s["animation"] = {"method": "kenburns", "direction": "zoom_in_slow", "intensity": 0.08}
                animated_count -= 1

    # Generate 3 alternative titles for A/B testing
    if "title" in script:
        try:
            alt_prompt = f"""Generate 3 alternative YouTube Shorts titles for this video topic: "{topic}"
The current title is: "{script['title']}"
Rules:
- Each title must be under 80 characters
- Different angle/hook from the current title
- Language: {lang}
- Highly clickable, curiosity-driven, viral potential
Return ONLY a JSON array of 3 strings, no explanation."""
            alt_raw = llm(alt_prompt, cfg)
            alt_raw = re.sub(r"^```json\s*", "", alt_raw.strip())
            alt_raw = re.sub(r"\s*```$", "", alt_raw)
            try:
                alt_titles = json.loads(alt_raw)
            except json.JSONDecodeError:
                match = re.search(r"\[.*\]", alt_raw, re.DOTALL)
                alt_titles = json.loads(match.group()) if match else []
            if isinstance(alt_titles, list):
                script["alt_titles"] = [str(t) for t in alt_titles[:3]]
        except Exception:
            script["alt_titles"] = []

    return script


def main():
    parser = argparse.ArgumentParser(description="Generate structured video script")
    parser.add_argument("topic", help="Video topic")
    parser.add_argument("--output", default=None, help="Output directory")
    args = parser.parse_args()

    cfg = load_config()

    if args.output is None:
        import datetime
        date_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_topic = re.sub(r"[^\w]", "_", args.topic)[:30]
        args.output = os.path.join(ROOT, "output", f"{date_str}_{safe_topic}")

    os.makedirs(args.output, exist_ok=True)
    os.makedirs(os.path.join(args.output, "assets"), exist_ok=True)

    print(f"Generating script for: {args.topic}")
    script = generate_script(args.topic, cfg)

    script_path = os.path.join(args.output, "script.json")
    with open(script_path, "w", encoding="utf-8") as f:
        json.dump(script, f, indent=2, ensure_ascii=False)

    print(f"Script saved: {script_path}")
    print(f"Title: {script.get('title', 'N/A')}")
    print(f"Scenes: {len(script.get('scenes', []))}")
    animated = sum(1 for s in script.get("scenes", []) if s.get("type") == "animated")
    print(f"Animated: {animated}, Ken Burns: {len(script.get('scenes', [])) - animated}")

    return script_path


if __name__ == "__main__":
    main()
