# MoneyMachine

Automated YouTube Shorts generation and publishing pipeline. Zero-cost video production using local AI and free-tier APIs.

> Extended and customized by [Valentin Ayesa](https://github.com/Valen18) | [VA360.pro](https://va360.pro) | [VA360 Academy](https://va360.academy)

### Based on

This project is a **fork/extension** of [MoneyPrinterV2](https://github.com/FujiwaraChoki/MoneyPrinterV2) by [@FujiwaraChoki](https://github.com/FujiwaraChoki). The original repo provides the core CLI for automated video generation. This version adds:

- **Web dashboard** (Flask) for multi-channel management
- **Scheduler** for fully autonomous generation and publishing
- **Custom pipeline** with Gemini images, Kie.ai animation, Edge TTS, and Faster-Whisper subtitles
- **Multi-channel YouTube publishing** via Selenium
- **Stats scraping** from YouTube Studio

All credit for the original concept and base code goes to the original author.

---

## What it does

MoneyMachine takes a topic and produces a fully finished YouTube Short — script, images, animation, voiceover, subtitles, composition — then publishes it automatically. No manual editing required.

```
Topic  -->  LLM Script  -->  AI Images  -->  Animation  -->  TTS + Music  -->  Subtitles  -->  Final Video  -->  YouTube Upload
```

### Stack (all free)

| Step | Technology | Cost |
|------|-----------|------|
| Scripts | Ollama (gemma3:12b) | Free (local) |
| Images | Gemini API | Free tier (~1500 req/day) |
| Animation | Kie.ai API / Ken Burns | Free / Free (local) |
| Voice | Edge TTS (Microsoft) | Free |
| Subtitles | Faster-Whisper (CUDA) | Free (local) |
| Composition | MoviePy | Free |
| Publishing | Selenium + Firefox | Free |
| Dashboard | Flask + SQLite | Free |

---

## Quick Start

### Prerequisites

| Requirement | Details |
|-------------|---------|
| OS | Windows 10/11 |
| Python | 3.12+ |
| GPU | NVIDIA with CUDA (8GB+ VRAM recommended) |
| RAM | 16GB minimum, 32GB recommended |
| Ollama | Installed with a model (e.g. `gemma3:12b`) |
| Firefox | Installed, with a profile logged into YouTube |
| ImageMagick | Installed (for subtitle rendering) |

### 1. Clone the repo

```bash
git clone https://github.com/Valen18/VA360-MCH-VIDEO.git
cd VA360-MCH-VIDEO
```

### 2. Set up the Python environment

```bash
python -m venv venv
venv\Scripts\activate
pip install flask flask-sqlalchemy edge-tts ollama moviepy==1.0.3 Pillow faster-whisper selenium webdriver_manager soundfile numpy requests tzdata
```

### 3. Set up external dependencies

```bash
# Clone MoneyPrinterV2 (used for its venv and base config)
git clone https://github.com/FujiwaraChoki/MoneyPrinterV2.git

# Install Ollama and pull a model
ollama pull gemma3:12b
```

### 4. Configure environment variables

Copy the example and fill in your keys:

```bash
cp .env.example .env
```

```env
GEMINI_API_KEY=your_gemini_api_key_here
KIE_API_KEY=your_kie_api_key_here
```

- **Gemini API Key**: Get one free at [Google AI Studio](https://aistudio.google.com/apikey)
- **Kie.ai API Key**: Get one at [Kie.ai](https://kie.ai)

### 5. Set up pipeline config

Create `pipeline/config.json`:

```json
{
  "channel": "Your Channel Name",
  "api_key_env": "GEMINI_API_KEY",
  "ollama_model": "gemma3:12b",
  "ollama_url": "http://localhost:11434",
  "voice": "en-US-BrianNeural",
  "subtitle_color": "#FFFF00",
  "fps": 30
}
```

### 6. Add media assets

Place these files manually (not included due to size):

```
pipeline/
  music/          <-- Background music (.wav/.mp3)
  overlays/       <-- Particle overlays (.mp4 with transparency)
  fonts/          <-- Subtitle font (.ttf)
  assets/logo.png <-- Your channel logo (included)
```

### 7. Launch

```bash
# Start the webapp
cd webapp
python app.py
# Visit http://localhost:5000

# In a second terminal, start the scheduler
cd webapp
python scheduler.py
```

Or on Windows, create a `start.bat`:

```bat
@echo off
start /min cmd /c "cd /d webapp && python app.py"
start /min cmd /c "cd /d webapp && python scheduler.py"
```

---

## How it works

### Webapp (http://localhost:5000)

- **Dashboard**: overview of all channels, videos, scheduler status
- **Channels**: create multiple channels with independent configs (voice, style, schedule, branding)
- **Pipeline Editor**: visual config for each generation step
- **Video Detail**: progress tracking, script preview, YouTube stats

### Pipeline (6 steps)

1. **Script** (`generate_script.py`) — LLM generates a structured JSON with scenes, timings, and image prompts
2. **Images** (`generate_images.py`) — Gemini generates one 9:16 image per scene
3. **Animation** (`animate_kie.py` / `generate_kenburns.py`) — AI animation for key scenes, Ken Burns for the rest
4. **Audio** (`generate_audio.py`) — Edge TTS with progressive SSML + background music
5. **Subtitles** (`generate_subtitles.py`) — Faster-Whisper word-level timestamps
6. **Compose** (`compose.py`) — MoviePy assembles everything: clips + audio + subtitles + overlay + logo

### Scheduler

| Time | Action |
|------|--------|
| Night (22:00-07:00) | Generates videos automatically |
| Day (10:00-22:00) | Publishes to YouTube (1 every 30 min) |
| 12:00 & 18:00 | Scrapes YouTube Studio stats |

The scheduler auto-generates topic ideas based on channel performance, manages the pipeline queue (one video at a time), and handles multi-channel switching via Selenium.

### Publishing

- Uses Selenium with a pre-authenticated Firefox profile
- Supports multiple YouTube channels under the same Google account
- Automatic channel switching before upload
- Configurable visibility (public/unlisted/private)

---

## Project Structure

```
VA360-MCH-VIDEO/
├── webapp/                  # Flask web application
│   ├── app.py               # Web server + routes
│   ├── bridge.py            # DB-to-pipeline bridge
│   ├── scheduler.py         # Automation daemon
│   ├── publisher.py         # YouTube upload (Selenium)
│   └── templates/           # HTML (Tailwind CSS)
│
├── pipeline/                # Video generation engine
│   └── src/
│       ├── run_pipeline.py  # Orchestrator
│       ├── generate_script.py
│       ├── generate_images.py
│       ├── animate_kie.py
│       ├── generate_kenburns.py
│       ├── generate_audio.py
│       ├── generate_subtitles.py
│       └── compose.py
│
├── .env.example             # Required environment variables
├── DOCS.md                  # Full technical documentation (Spanish)
└── guion-tecnico.md         # Pipeline specification (Spanish)
```

---

## Scheduler CLI flags

```bash
python scheduler.py              # Normal mode (respects schedule)
python scheduler.py --now        # Force immediate generation
python scheduler.py --publish    # Force immediate publishing
```

---

## Troubleshooting

| Problem | Solution |
|---------|----------|
| Scheduler won't start | Check Ollama is running: `ollama list` |
| Video stuck in "generating" | Reset status in DB (see DOCS.md) |
| Firefox won't open for publishing | Close ALL Firefox windows first |
| Gemini images fail | Check `GEMINI_API_KEY` env var; free tier = ~1500 req/day |
| Subtitles read XML tags | Ensure `use_ssml=True` in channel config |

---

## Running costs

| Resource | Monthly cost |
|----------|-------------|
| All AI (LLM, TTS, subtitles, animation) | $0 (local/free) |
| Gemini API (images) | $0 (free tier) |
| Electricity (GPU) | ~$5-10 |
| **Total** | **~$5-10/month** |

---

## About

This project is part of the [VA360](https://va360.pro) ecosystem — tools and automation for content creators and digital entrepreneurs.

Learn automation, AI agents, and no-code development at [VA360 Academy](https://va360.academy).

## License

MIT
