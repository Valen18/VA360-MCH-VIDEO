"""
MoneyMachine Scheduler Daemon
=============================
Runs continuously. For each channel with auto_enabled=True:

- 22:00 Madrid → Start generating videos from "idea" queue
- 07:00 Madrid → Stop generating, start publishing "ready" videos (max 20/day)

Usage: python scheduler.py
"""

import os
import sys
import time
import datetime
import threading
import json
import re

# Ensure we can import from webapp
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import app, db, Channel, Video, VideoStat
from bridge import run_pipeline_for_video
from publisher import upload_to_youtube, scrape_video_stats
from scheduler_status import update_status, log

try:
    import zoneinfo
    MADRID = zoneinfo.ZoneInfo("Europe/Madrid")
except ImportError:
    from datetime import timezone, timedelta
    MADRID = timezone(timedelta(hours=1))  # CET fallback


def now_madrid():
    return datetime.datetime.now(MADRID)


def is_weekend():
    """Check if today is Saturday or Sunday."""
    return now_madrid().weekday() >= 5  # 5=Saturday, 6=Sunday


def is_generation_window():
    """
    Check if current time is in the generation window (Madrid time).
    Weekdays: 22:00 - 07:00
    Weekends: 19:00 - 08:00 (extended)
    """
    t = now_madrid().time()
    if is_weekend():
        return t >= datetime.time(19, 0) or t < datetime.time(8, 0)
    else:
        return t >= datetime.time(22, 0) or t < datetime.time(7, 0)


def is_publish_window():
    """Publish window: 10:00 onwards (outside generation window). Skips if publish is paused."""
    # Check if publishing is paused via a flag file
    pause_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "publish_paused.flag")
    if os.path.exists(pause_file):
        return False
    t = now_madrid().time()
    if is_generation_window():
        return False
    return t >= datetime.time(10, 0)


def get_today_published_count(channel_id):
    """Count videos published today for a channel."""
    today = datetime.date.today()
    return Video.query.filter(
        Video.channel_id == channel_id,
        Video.status == "published",
        Video.publish_date >= datetime.datetime.combine(today, datetime.time.min),
    ).count()


def get_today_generated_count(channel_id):
    """Count videos generated (ready or published) today for a channel."""
    today = datetime.date.today()
    return Video.query.filter(
        Video.channel_id == channel_id,
        Video.status.in_(["ready", "published", "generating"]),
        Video.created_at >= datetime.datetime.combine(today, datetime.time.min),
    ).count()


def get_top_performing_videos(channel_id, limit=5):
    """Get the best performing videos for a channel based on views."""
    top = (
        db.session.query(Video, VideoStat)
        .join(VideoStat, Video.id == VideoStat.video_id)
        .filter(Video.channel_id == channel_id, Video.status == "published")
        .order_by(VideoStat.views.desc())
        .limit(limit)
        .all()
    )
    return [(v.topic, v.title, s.views) for v, s in top]


def get_existing_topics(channel_id, limit=100):
    """Get existing topics to avoid duplicates."""
    videos = Video.query.filter_by(channel_id=channel_id).order_by(
        Video.created_at.desc()
    ).limit(limit).all()
    return [v.topic for v in videos]


def ensure_idea_buffer(channel):
    """
    Smart idea generation:
    1. Check what topics performed best (most views)
    2. Generate new ideas weighted towards successful themes
    3. Mix in fresh/experimental ideas to discover new winners
    """
    idea_count = Video.query.filter_by(channel_id=channel.id, status="idea").count()
    needed = channel.auto_ideas_buffer - idea_count

    if needed <= 0:
        return

    print(f"  [{channel.name}] Generating {needed} new ideas...")

    # Get top performers and existing topics
    top_videos = get_top_performing_videos(channel.id, limit=5)
    existing_topics = get_existing_topics(channel.id, limit=100)

    # Build the prompt based on whether we have performance data
    if top_videos:
        top_section = "\n".join(
            f"  - \"{topic}\" (title: \"{title}\", {views} views)"
            for topic, title, views in top_videos
        )
        prompt = f"""You are a viral YouTube Shorts content strategist for a channel about "{channel.niche}".

PERFORMANCE DATA — these are the channel's TOP performing videos:
{top_section}

Based on this data, generate {needed} new video ideas following these rules:

1. **60% similar to winners**: Generate ideas that explore the SAME themes, angles, or psychological hooks that made the top videos successful. Go deeper into those subjects, find related angles, or create "part 2" style followups.
2. **40% fresh exploration**: Generate ideas that are still within the niche but explore NEW angles that haven't been tried yet. These are experiments to discover new winning topics.

IMPORTANT RULES:
- Each idea must be a specific, clickbait-worthy topic (one sentence)
- Do NOT repeat any of these existing topics: {existing_topics[:50]}
- Make titles that create curiosity gaps ("The reason why...", "What happens when...", "The dark truth about...")
- Language: {channel.language}

Return ONLY a JSON array of strings. No markdown, no explanation."""

    else:
        # No performance data yet — generate diverse ideas
        prompt = f"""Generate {needed} viral YouTube Shorts video ideas about "{channel.niche}".

Rules:
- Each idea must be specific, intriguing, and clickbait-worthy (one sentence each)
- Create curiosity gaps ("The reason why...", "What happens when...", "The dark truth about...")
- Mix different sub-topics within the niche to discover what resonates
- Do NOT repeat these existing topics: {existing_topics[:50]}
- Language: {channel.language}

Return ONLY a JSON array of strings. No markdown, no explanation."""

    try:
        import ollama
        client = ollama.Client(host=channel.llm_base_url)
        resp = client.chat(
            model=channel.llm_model,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = resp["message"]["content"].strip()
        raw = re.sub(r"^```json\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)

        # Parse JSON
        try:
            ideas = json.loads(raw)
        except json.JSONDecodeError:
            match = re.search(r"\[.*\]", raw, re.DOTALL)
            ideas = json.loads(match.group()) if match else []

        if not isinstance(ideas, list):
            ideas = [ideas]

        # Deduplicate against existing
        existing_lower = {t.lower() for t in existing_topics}
        new_ideas = [
            str(idea) for idea in ideas
            if str(idea).lower() not in existing_lower
        ][:needed]

        for topic in new_ideas:
            v = Video(channel_id=channel.id, topic=topic, status="idea")
            db.session.add(v)
        db.session.commit()

        if top_videos:
            print(f"  [{channel.name}] Added {len(new_ideas)} ideas (inspired by top: '{top_videos[0][0][:40]}...')")
        else:
            print(f"  [{channel.name}] Added {len(new_ideas)} ideas (exploration mode)")

    except Exception as e:
        print(f"  [{channel.name}] Failed to generate ideas: {e}")


def recover_stuck_videos():
    """
    Recover videos stuck in 'generating' after a crash/restart.
    If they have an output_dir with assets, re-launch the pipeline to resume.
    If no output_dir, reset to 'idea'.
    """
    with app.app_context():
        stuck = Video.query.filter_by(status="generating").all()
        if not stuck:
            return

        for video in stuck:
            if video.output_dir and os.path.isdir(video.output_dir):
                # Has partial output — check what's done
                assets_dir = os.path.join(video.output_dir, "assets")
                has_images = any(f.endswith(".png") for f in os.listdir(assets_dir)) if os.path.isdir(assets_dir) else False
                has_final = os.path.exists(os.path.join(video.output_dir, "final.mp4"))

                if has_final:
                    # Video was actually completed but status wasn't updated
                    log(f"Recovering completed video: {video.topic[:40]}", "success", "", video.id)
                    import sqlite3 as _sql
                    conn = _sql.connect(os.path.join(os.path.dirname(os.path.abspath(__file__)), "pipeline.db"))
                    conn.execute("UPDATE video SET status='ready' WHERE id=?", (video.id,))
                    conn.commit()
                    conn.close()
                elif has_images:
                    # Has partial assets — will resume (pipeline skips existing files)
                    log(f"Will resume generation: {video.topic[:40]} (has partial assets)", "info", "", video.id)
                    # Leave as 'generating' — generation_cycle will pick it up
                else:
                    # No useful assets — reset
                    log(f"Resetting stuck video (no assets): {video.topic[:40]}", "info", "", video.id)
                    video.status = "idea"
                    video.output_dir = None
            else:
                # No output dir at all — reset
                log(f"Resetting stuck video (no output): {video.topic[:40]}", "info", "", video.id)
                video.status = "idea"
                video.output_dir = None

        db.session.commit()


def ensure_ollama_running():
    """Make sure Ollama is alive before generating. Fix for Wan killing it."""
    import urllib.request
    try:
        urllib.request.urlopen("http://127.0.0.1:11434/", timeout=3)
        return True
    except Exception:
        log("Ollama is down. Restarting...", "error", "Scheduler")
        os.system('start "" /b ollama serve')
        import time as _t
        for _ in range(15):
            _t.sleep(2)
            try:
                urllib.request.urlopen("http://127.0.0.1:11434/", timeout=3)
                log("Ollama restarted OK", "success", "Scheduler")
                return True
            except Exception:
                pass
        log("CRITICAL: Cannot restart Ollama", "error", "Scheduler")
        return False


def generation_cycle():
    """One cycle of the generation loop."""
    # Check GPU lock — if Wan is running, don't start anything
    wan_pid_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "pipeline", ".wan_running.pid"))
    if os.path.exists(wan_pid_path):
        try:
            pid = int(open(wan_pid_path).read().strip())
            import subprocess as _chk
            result = _chk.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True, timeout=5)
            if str(pid) in result.stdout:
                print(f"  Wan 2.1 is using GPU (PID {pid}), waiting...", flush=True)
                return
            else:
                os.remove(wan_pid_path)  # Stale PID
        except Exception:
            try:
                os.remove(wan_pid_path)
            except Exception:
                pass

    # Always verify Ollama is running before generating
    if not ensure_ollama_running():
        return

    with app.app_context():
        channels = Channel.query.filter_by(auto_enabled=True).all()

        if not channels:
            return

        for channel in channels:
            # Check daily limit
            today_count = get_today_generated_count(channel.id)
            max_daily = channel.auto_max_videos_per_day

            if today_count >= max_daily:
                print(f"  [{channel.name}] Daily limit reached ({today_count}/{max_daily})")
                continue

            # Ensure we have ideas
            ensure_idea_buffer(channel)

            # Simple check: ANY video with status='generating' = wait
            generating_count = Video.query.filter_by(
                channel_id=channel.id, status="generating"
            ).count()

            if generating_count > 0:
                print(f"  [{channel.name}] Already generating ({generating_count}), waiting...")
                continue

            stuck_to_resume = None

            # Pick what to generate: resume stuck, or start new
            if stuck_to_resume:
                next_video = stuck_to_resume
                log(f"Resuming: {next_video.topic[:40]}", "info", channel.name, next_video.id)
            else:
                next_video = Video.query.filter_by(
                    channel_id=channel.id, status="idea"
                ).order_by(Video.created_at.asc()).first()

            if not next_video:
                print(f"  [{channel.name}] No ideas to generate")
                continue

            # Start/resume generation
            print(f"  [{channel.name}] Generating: {next_video.topic[:50]}...", flush=True)
            next_video.status = "generating"
            db.session.commit()

            # Snapshot ORM data for the thread (avoids detached session errors)
            video_data = {
                "id": next_video.id,
                "topic": next_video.topic,
                "output_dir": next_video.output_dir,  # None for new, path for resume
            }
            channel_data = {
                "id": channel.id,
                "name": channel.name,
                "animation_enabled": channel.animation_enabled,
            }

            from bridge import channel_to_config
            config = channel_to_config(channel)

            thread = threading.Thread(
                target=run_pipeline_for_video,
                args=(config, video_data, channel_data, app),
                daemon=True,
            )
            thread.start()


def publish_cycle():
    """Publish ready videos via Selenium Firefox upload."""
    with app.app_context():
        channels = Channel.query.filter_by(auto_enabled=True).all()

        for channel in channels:
            if not channel.firefox_profile:
                print(f"  [{channel.name}] No Firefox profile configured, skipping publish")
                continue

            today_published = get_today_published_count(channel.id)
            max_daily = channel.auto_max_videos_per_day

            if today_published >= max_daily:
                print(f"  [{channel.name}] Daily publish limit reached ({today_published}/{max_daily})")
                continue

            # Publish only 1 video per cycle (cycle runs every 30 min = 1 video/30min)
            next_video = Video.query.filter_by(
                channel_id=channel.id, status="ready"
            ).order_by(Video.created_at.asc()).first()

            if not next_video:
                continue

            if not next_video.video_path or not os.path.exists(next_video.video_path):
                log(f"Video file missing: {next_video.video_path}", "error", channel.name)
                next_video.status = "failed"
                db.session.commit()
                continue

            log(f"Publishing: {next_video.topic[:50]}", "info", channel.name, next_video.id)
            next_video.status = "publishing"
            db.session.commit()

            result = upload_to_youtube(
                video_path=next_video.video_path,
                title=next_video.title or next_video.topic[:100],
                description=next_video.description or next_video.topic,
                firefox_profile=channel.firefox_profile,
                youtube_channel_name=channel.youtube_channel_name,
                visibility=channel.publish_visibility or "public",
                headless=True,
            )

            if result["success"]:
                next_video.status = "published"
                next_video.publish_date = datetime.datetime.utcnow()
                if result["url"]:
                    next_video.video_url = result["url"]
                log(f"Published: {result['url']}", "success", channel.name, next_video.id)
            else:
                next_video.status = "ready"  # Retry next cycle
                log(f"Publish failed: {result['error']}", "error", channel.name, next_video.id)

            db.session.commit()


def stats_cycle():
    """Scrape stats for all published videos."""
    with app.app_context():
        channels = Channel.query.filter_by(auto_enabled=True).all()

        for channel in channels:
            if not channel.firefox_profile:
                continue

            published_videos = Video.query.filter_by(
                channel_id=channel.id, status="published"
            ).all()

            if not published_videos:
                continue

            # Only scrape stats once per day per video
            today = datetime.date.today()
            videos_to_scrape = []
            for video in published_videos:
                if not getattr(video, "video_url", None):
                    continue
                existing_stat = VideoStat.query.filter_by(
                    video_id=video.id, date=today
                ).first()
                if not existing_stat:
                    videos_to_scrape.append(video)

            if not videos_to_scrape:
                continue

            print(f"  [{channel.name}] Scraping stats for {len(videos_to_scrape)} videos...")

            for video in videos_to_scrape[:10]:  # Max 10 per cycle to avoid long sessions
                try:
                    stats = scrape_video_stats(
                        video.video_url,
                        channel.firefox_profile,
                        headless=True,
                    )

                    if stats:
                        stat = VideoStat(
                            video_id=video.id,
                            date=today,
                            views=stats.get("views", 0),
                            likes=stats.get("likes", 0),
                            comments=stats.get("comments", 0),
                            watch_time_hours=stats.get("watch_time_hours", 0),
                        )
                        db.session.add(stat)
                        db.session.commit()
                        print(f"    {video.title[:30]}: {stats.get('views', 0)} views")

                except Exception as e:
                    print(f"    Stats error for {video.id}: {e}")

                time.sleep(5)  # Don't spam YouTube


def main():
    import sys
    force_generate = "--now" in sys.argv or "--generate" in sys.argv
    force_publish = "--publish" in sys.argv

    print("=" * 60)
    print("  MONEYMACHINE SCHEDULER")
    print(f"  Started: {now_madrid().strftime('%Y-%m-%d %H:%M:%S')} (Madrid)")
    print(f"  Weekday window: 22:00 - 07:00")
    print(f"  Weekend window: 19:00 - 08:00")
    if force_generate:
        print(f"  MODE: --now (forcing generation immediately)")
    if force_publish:
        print(f"  MODE: --publish (forcing publish immediately)")
    print("=" * 60)

    with app.app_context():
        enabled = Channel.query.filter_by(auto_enabled=True).count()
        total = Channel.query.count()
        print(f"  Channels: {enabled}/{total} auto-enabled")
        print(f"  Today is: {'Weekend' if is_weekend() else 'Weekday'}")

    # Reset ALL stuck videos to idea on startup (clean slate)
    print("  Resetting stuck videos...", flush=True)
    with app.app_context():
        stuck = Video.query.filter(Video.status.in_(["generating", "failed"])).all()
        for v in stuck:
            v.status = "idea"
            # Keep output_dir for resume!
        db.session.commit()
        if stuck:
            print(f"  Reset {len(stuck)} stuck videos to idea (output_dir preserved)", flush=True)

    while True:
        t = now_madrid()
        current_time = t.strftime("%H:%M")

        if force_generate or is_generation_window():
            print(f"\n[{current_time}] Generation window — checking channels...", flush=True)
            with app.app_context():
                generating = Video.query.filter_by(status="generating").count()
                ideas = Video.query.filter_by(status="idea").count()
                ready = Video.query.filter_by(status="ready").count()
                update_status({
                    "mode": "generating + publishing",
                    "window": "weekend 19:00-08:00" if is_weekend() else "weekday 22:00-07:00",
                    "generating_now": generating,
                    "ideas_queued": ideas,
                    "ready_to_publish": ready,
                    "last_action": f"Generation + publish cycle at {current_time}",
                })
            generation_cycle()

            # Publish in a separate thread (only during publish window, not during forced --now generation)
            if is_publish_window() and not force_generate:
                try:
                    pub_thread = threading.Thread(target=publish_cycle, daemon=True)
                    pub_thread.start()
                except Exception:
                    pass

            if force_generate:
                time.sleep(60)  # 1 min between checks (was 30s, too aggressive)
            else:
                time.sleep(300)

        elif force_publish or is_publish_window():
            print(f"\n[{current_time}] Publish window — publishing & scraping stats...", flush=True)
            with app.app_context():
                ready = Video.query.filter_by(status="ready").count()
                publishing = Video.query.filter_by(status="publishing").count()
                generating = Video.query.filter_by(status="generating").count()
                ideas = Video.query.filter_by(status="idea").count()
                published_today = sum(
                    get_today_published_count(ch.id)
                    for ch in Channel.query.filter_by(auto_enabled=True).all()
                )
                update_status({
                    "mode": "publishing",
                    "window": "publish window",
                    "generating_now": generating,
                    "publishing_now": publishing,
                    "ideas_queued": ideas,
                    "ready_to_publish": ready,
                    "published_today": published_today,
                    "last_action": f"Publish cycle at {current_time}",
                })
            publish_cycle()

            # Log a status summary after each publish cycle
            with app.app_context():
                r = Video.query.filter_by(status="ready").count()
                p = Video.query.filter_by(status="publishing").count()
                pub = sum(get_today_published_count(ch.id) for ch in Channel.query.filter_by(auto_enabled=True).all())
                if r > 0 or p > 0:
                    log(f"Status: {r} ready, {p} publishing, {pub} published today", "info", "Scheduler")

            hour = t.hour
            if hour in (12, 18):
                stats_cycle()

            if force_publish:
                time.sleep(30)
            else:
                time.sleep(1800)

        else:
            time.sleep(60)


if __name__ == "__main__":
    main()
