"""
Step 5: Generate word-level subtitles from narration using Whisper.
Usage: python src/generate_subtitles.py output/001/
"""

import json
import os
import argparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_config():
    with open(os.path.join(ROOT, "config.json")) as f:
        return json.load(f)


def generate_word_subtitles(audio_path: str, output_srt: str, output_json: str):
    """
    Generate word-level timestamps using faster-whisper.
    Returns list of {word, start, end} dicts.
    """
    from faster_whisper import WhisperModel

    model = WhisperModel("base", device="cuda", compute_type="float16")
    segments, _ = model.transcribe(audio_path, word_timestamps=True)

    words = []
    for segment in segments:
        if segment.words:
            for w in segment.words:
                words.append({
                    "word": w.word.strip(),
                    "start": round(w.start, 3),
                    "end": round(w.end, 3),
                })

    # Write SRT (grouped in chunks of N words)
    chunk_size = 3
    srt_lines = []
    idx = 1
    for i in range(0, len(words), chunk_size):
        chunk = words[i:i+chunk_size]
        start = chunk[0]["start"]
        end = chunk[-1]["end"]
        text = " ".join(w["word"] for w in chunk)

        srt_lines.append(str(idx))
        srt_lines.append(f"{_fmt_ts(start)} --> {_fmt_ts(end)}")
        srt_lines.append(text)
        srt_lines.append("")
        idx += 1

    with open(output_srt, "w", encoding="utf-8") as f:
        f.write("\n".join(srt_lines))

    # Write word-level JSON for word-by-word highlighting in compose
    with open(output_json, "w", encoding="utf-8") as f:
        json.dump(words, f, indent=2, ensure_ascii=False)

    return words


def _fmt_ts(seconds: float) -> str:
    ms = max(0, int(round(seconds * 1000)))
    h = ms // 3600000
    m = (ms % 3600000) // 60000
    s = (ms % 60000) // 1000
    ml = ms % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ml:03d}"


def main():
    parser = argparse.ArgumentParser(description="Generate word-level subtitles")
    parser.add_argument("project_dir", help="Project output directory")
    args = parser.parse_args()

    cfg = load_config()
    script_path = os.path.join(args.project_dir, "script.json")
    assets_dir = os.path.join(args.project_dir, "assets")

    with open(script_path, "r", encoding="utf-8") as f:
        script = json.load(f)

    narr_path = script.get("audio", {}).get("narration_path")
    if not narr_path or not os.path.exists(narr_path):
        narr_path = os.path.join(assets_dir, "narration.mp3")

    srt_path = os.path.join(assets_dir, "subtitles.srt")
    words_path = os.path.join(assets_dir, "words.json")

    print(f"Generating word-level subtitles from {narr_path}...")
    words = generate_word_subtitles(narr_path, srt_path, words_path)
    print(f"  {len(words)} words detected")
    print(f"  SRT: {srt_path}")
    print(f"  Words JSON: {words_path}")

    # Update script
    script["subtitles_srt"] = srt_path
    script["subtitles_words"] = words_path

    with open(script_path, "w", encoding="utf-8") as f:
        json.dump(script, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()
