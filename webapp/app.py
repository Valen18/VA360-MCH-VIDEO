"""
MoneyMachine — Video Pipeline Manager
Flask web application for managing multi-channel automated video generation.
"""

import os
import json
import datetime
from flask import Flask, render_template, request, jsonify, redirect, url_for, send_from_directory
from flask_sqlalchemy import SQLAlchemy

ROOT = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{os.path.join(ROOT, 'pipeline.db')}"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["UPLOAD_FOLDER"] = os.path.join(ROOT, "static", "uploads")
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.jinja_env.auto_reload = True
app.secret_key = "darkmotivelab-2026"

db = SQLAlchemy(app)


# ── Models ──────────────────────────────────────────────────────────────

class Channel(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    niche = db.Column(db.String(200))
    language = db.Column(db.String(50), default="English")
    logo_path = db.Column(db.String(300))

    # Branding
    color_primary = db.Column(db.String(20), default="#8B0000")
    color_accent = db.Column(db.String(20), default="#FFFF00")
    tagline = db.Column(db.String(200), default="")

    # LLM
    llm_model = db.Column(db.String(100), default="gemma3:12b")
    llm_base_url = db.Column(db.String(200), default="http://127.0.0.1:11434")

    # Image generation
    image_provider = db.Column(db.String(50), default="gemini")
    image_model = db.Column(db.String(100), default="gemini-3.1-flash-image-preview")
    image_aspect_ratio = db.Column(db.String(10), default="9:16")

    # TTS
    tts_voice = db.Column(db.String(100), default="en-US-BrianNeural")
    tts_rate = db.Column(db.String(20), default="-15%")
    tts_pitch = db.Column(db.String(20), default="-8Hz")
    tts_use_ssml = db.Column(db.Boolean, default=True)

    # Music
    music_volume = db.Column(db.Float, default=0.25)
    music_style = db.Column(db.String(50), default="dark_ambient")

    # Overlay
    overlay_enabled = db.Column(db.Boolean, default=True)
    overlay_opacity = db.Column(db.Float, default=0.3)
    overlay_blend = db.Column(db.String(20), default="screen")

    # Subtitles
    subtitle_font = db.Column(db.String(100), default="bold_font.ttf")
    subtitle_color = db.Column(db.String(20), default="#FFFF00")
    subtitle_stroke_color = db.Column(db.String(20), default="#000000")
    subtitle_stroke_width = db.Column(db.Integer, default=4)
    subtitle_size = db.Column(db.Integer, default=80)
    subtitle_position_y = db.Column(db.Float, default=0.78)

    # Animation
    animation_enabled = db.Column(db.Boolean, default=True)
    animation_max_pct = db.Column(db.Float, default=0.4)
    animation_steps = db.Column(db.Integer, default=20)
    animation_resolution = db.Column(db.String(20), default="480x832")

    # Video output
    video_fps = db.Column(db.Integer, default=30)
    video_duration_target = db.Column(db.Integer, default=50)
    video_bitrate = db.Column(db.String(10), default="10M")

    # Schedule
    schedule_start = db.Column(db.String(10), default="22:00")
    schedule_end = db.Column(db.String(10), default="07:00")
    schedule_timezone = db.Column(db.String(50), default="Europe/Madrid")

    # YouTube publishing
    firefox_profile = db.Column(db.String(500), default="")
    youtube_channel_name = db.Column(db.String(200), default="")  # Display name to match when switching
    youtube_channel_id = db.Column(db.String(100), default="")    # UCxxxx ID (optional, for stats)

    # Twitter/X integration
    twitter_enabled = db.Column(db.Boolean, default=False)
    twitter_handle = db.Column(db.String(100), default="")

    # System prompt for script generation
    system_prompt = db.Column(db.Text, default="")

    # Automation
    auto_enabled = db.Column(db.Boolean, default=False)
    auto_max_videos_per_day = db.Column(db.Integer, default=20)
    auto_ideas_buffer = db.Column(db.Integer, default=25)
    publish_visibility = db.Column(db.String(20), default="public")  # public, unlisted, private
    publish_headless = db.Column(db.Boolean, default=True)  # Run Firefox without GUI

    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)
    videos = db.relationship("Video", backref="channel", lazy=True)
    assets = db.relationship("Asset", backref="channel", lazy=True)

    @property
    def video_count(self):
        return Video.query.filter_by(channel_id=self.id).count()

    @property
    def published_count(self):
        return Video.query.filter_by(channel_id=self.id, status="published").count()


class Video(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    channel_id = db.Column(db.Integer, db.ForeignKey("channel.id"), nullable=False)
    title = db.Column(db.String(200))
    description = db.Column(db.Text)
    topic = db.Column(db.String(300))
    script_json = db.Column(db.Text)
    status = db.Column(db.String(30), default="idea")  # idea, generating, ready, published, failed
    video_path = db.Column(db.String(500))
    video_url = db.Column(db.String(500))  # YouTube URL after publishing
    thumbnail_path = db.Column(db.String(500))
    output_dir = db.Column(db.String(500))
    alt_titles_json = db.Column(db.Text)   # JSON array of alternative titles (A/B testing)
    tweets_json = db.Column(db.Text)       # JSON array of promotional tweets
    duration_seconds = db.Column(db.Float)
    publish_date = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)
    stats = db.relationship("VideoStat", backref="video", lazy=True)

    @property
    def status_badge(self):
        colors = {
            "idea": "bg-gray-600",
            "generating": "bg-yellow-600 animate-pulse",
            "ready": "bg-blue-600",
            "publishing": "bg-purple-600 animate-pulse",
            "published": "bg-green-600",
            "failed": "bg-red-600",
        }
        return colors.get(self.status, "bg-gray-600")

    @property
    def latest_stats(self):
        return VideoStat.query.filter_by(video_id=self.id).order_by(VideoStat.date.desc()).first()


class VideoStat(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    video_id = db.Column(db.Integer, db.ForeignKey("video.id"), nullable=False)
    date = db.Column(db.Date, default=datetime.date.today)
    views = db.Column(db.Integer, default=0)
    likes = db.Column(db.Integer, default=0)
    comments = db.Column(db.Integer, default=0)
    watch_time_hours = db.Column(db.Float, default=0)
    impressions = db.Column(db.Integer, default=0)
    ctr = db.Column(db.Float, default=0)


class Asset(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    channel_id = db.Column(db.Integer, db.ForeignKey("channel.id"), nullable=False)
    type = db.Column(db.String(30))  # shape, music, font, overlay
    name = db.Column(db.String(200))
    file_path = db.Column(db.String(500))
    uploaded_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)


# ── Routes ──────────────────────────────────────────────────────────────

@app.route("/")
def dashboard():
    from scheduler_status import read_status
    channels = Channel.query.all()
    total_videos = Video.query.count()
    published = Video.query.filter_by(status="published").count()
    ready = Video.query.filter_by(status="ready").count()
    generating = Video.query.filter_by(status="generating").count()
    ideas = Video.query.filter_by(status="idea").count()
    active_videos = Video.query.filter(Video.status.in_(["generating", "publishing"])).order_by(Video.created_at.desc()).all()
    recent_videos = Video.query.order_by(Video.created_at.desc()).limit(10).all()
    scheduler = read_status()

    # Calculate next publish countdown
    next_publish_in = None
    for l in reversed(scheduler.get("logs", [])):
        if "Published:" in l.get("message", "") and l.get("level") == "success":
            try:
                h, m, s = map(int, l["time"].split(":"))
                now = datetime.datetime.now()
                last_pub = now.replace(hour=h, minute=m, second=s)
                remaining = int((last_pub + datetime.timedelta(minutes=30) - now).total_seconds())
                next_publish_in = f"{remaining // 60}m {remaining % 60}s" if remaining > 0 else "imminent"
            except Exception:
                pass
            break
    scheduler["next_publish_in"] = next_publish_in

    return render_template("dashboard.html",
                           channels=channels,
                           total_videos=total_videos,
                           published=published,
                           ready=ready,
                           generating=generating,
                           ideas=ideas,
                           active_videos=active_videos,
                           recent_videos=recent_videos,
                           scheduler=scheduler)


@app.route("/reporting")
def reporting():
    import sqlite3
    conn = sqlite3.connect(os.path.join(ROOT, "pipeline.db"))
    conn.row_factory = sqlite3.Row

    # Videos per day — use publish_date for published count, created_at for generated count
    daily = conn.execute("""
        SELECT day, sum(generated) as total, sum(published) as published,
               sum(ready) as ready, sum(failed) as failed,
               round(avg(avg_dur), 1) as avg_duration
        FROM (
            SELECT date(created_at) as day,
                   1 as generated, 0 as published,
                   case when status='ready' then 1 else 0 end as ready,
                   case when status='failed' then 1 else 0 end as failed,
                   duration_seconds as avg_dur
            FROM video WHERE created_at IS NOT NULL
            UNION ALL
            SELECT date(publish_date) as day,
                   0 as generated, 1 as published,
                   0 as ready, 0 as failed, NULL as avg_dur
            FROM video WHERE publish_date IS NOT NULL
        )
        GROUP BY day
        ORDER BY day DESC
        LIMIT 30
    """).fetchall()

    # Per channel stats
    channels = conn.execute("""
        SELECT c.name, c.id,
               count(v.id) as total,
               sum(case when v.status='published' then 1 else 0 end) as published,
               sum(case when v.status='ready' then 1 else 0 end) as ready,
               sum(case when v.status='idea' then 1 else 0 end) as ideas
        FROM channel c
        LEFT JOIN video v ON v.channel_id = c.id
        GROUP BY c.id
    """).fetchall()

    # Total stats
    totals = conn.execute("""
        SELECT count(*) as total_videos,
               sum(case when status='published' then 1 else 0 end) as total_published,
               sum(case when status='ready' then 1 else 0 end) as total_ready,
               sum(case when status='failed' then 1 else 0 end) as total_failed,
               sum(case when status='idea' then 1 else 0 end) as total_ideas,
               round(sum(duration_seconds) / 3600.0, 1) as total_hours_content
        FROM video
    """).fetchone()

    # Cost calculation: everything is free except electricity
    cost_per_video = 0.0
    total_cost = 0.0

    # Generation times for recent videos
    gen_times = conn.execute("""
        SELECT id, title, topic, generation_times,
               generation_started_at, generation_finished_at
        FROM video
        WHERE generation_times IS NOT NULL
        ORDER BY id DESC LIMIT 20
    """).fetchall()

    conn.close()

    return render_template("reporting.html",
                           daily=daily, channels=channels,
                           totals=totals, cost_per_video=cost_per_video,
                           total_cost=total_cost, gen_times=gen_times)


@app.route("/api/scheduler-status")
def api_scheduler_status():
    from scheduler_status import read_status
    data = read_status()
    # Calculate next publish countdown
    for l in reversed(data.get("logs", [])):
        if "Published:" in l.get("message", "") and l.get("level") == "success":
            try:
                h, m, s = map(int, l["time"].split(":"))
                now = datetime.datetime.now()
                last_pub = now.replace(hour=h, minute=m, second=s)
                remaining = int((last_pub + datetime.timedelta(minutes=30) - now).total_seconds())
                data["next_publish_in"] = f"{remaining // 60}m {remaining % 60}s" if remaining > 0 else "imminent"
            except Exception as e:
                data["next_publish_debug"] = str(e)
            break
    return jsonify(data)


@app.route("/api/video/<int:video_id>/progress")
def api_video_progress(video_id):
    from scheduler_status import read_video_progress
    progress = read_video_progress(video_id)
    if not progress:
        # Check if stuck (generating for too long without progress updates)
        video = Video.query.get_or_404(video_id)
        if video.status == "generating":
            age = (datetime.datetime.utcnow() - video.created_at).total_seconds()
            if age > 3600:  # 1 hour without progress = likely stuck
                return jsonify({"step": "stuck", "percent": 0, "detail": "No progress for over 1 hour"})
    return jsonify(progress or {"step": "unknown", "percent": 0})


@app.route("/api/video/<int:video_id>/images")
def api_video_images(video_id):
    """Return list of generated images for a video being generated."""
    video = Video.query.get_or_404(video_id)
    if not video.output_dir:
        return jsonify({"images": []})
    assets_dir = os.path.join(video.output_dir, "assets")
    if not os.path.isdir(assets_dir):
        return jsonify({"images": []})
    images = sorted([f for f in os.listdir(assets_dir) if f.endswith(".png")])
    return jsonify({"images": images, "dir": assets_dir})


@app.route("/video-asset/<int:video_id>/<path:filename>")
def video_asset(video_id, filename):
    """Serve generated assets (images) for a video."""
    video = Video.query.get_or_404(video_id)
    if not video.output_dir:
        return "Not found", 404
    assets_dir = os.path.join(video.output_dir, "assets")
    return send_from_directory(assets_dir, filename)


@app.route("/channel/new", methods=["GET", "POST"])
def channel_new():
    if request.method == "POST":
        ch = Channel(
            name=request.form["name"],
            niche=request.form.get("niche", ""),
            language=request.form.get("language", "English"),
            tts_voice=request.form.get("tts_voice", "en-US-BrianNeural"),
            color_primary=request.form.get("color_primary", "#8B0000"),
            color_accent=request.form.get("color_accent", "#FFFF00"),
        )
        db.session.add(ch)
        db.session.commit()
        return redirect(url_for("channel_detail", channel_id=ch.id))
    return render_template("channel_form.html", channel=None)


@app.route("/channel/<int:channel_id>")
def channel_detail(channel_id):
    ch = Channel.query.get_or_404(channel_id)
    videos = Video.query.filter_by(channel_id=channel_id).order_by(Video.created_at.desc()).all()
    assets = Asset.query.filter_by(channel_id=channel_id).all()
    return render_template("channel_detail.html", channel=ch, videos=videos, assets=assets)


@app.route("/channel/<int:channel_id>/edit", methods=["GET", "POST"])
def channel_edit(channel_id):
    ch = Channel.query.get_or_404(channel_id)
    if request.method == "POST":
        f = request.form
        # Basic
        ch.name = f["name"]
        ch.niche = f.get("niche", "")
        ch.language = f.get("language", "English")
        ch.tagline = f.get("tagline", "")
        # Branding
        ch.system_prompt = f.get("system_prompt", "")
        ch.color_primary = f.get("color_primary", ch.color_primary)
        ch.color_accent = f.get("color_accent", ch.color_accent)
        ch.firefox_profile = f.get("firefox_profile", "")
        ch.youtube_channel_name = f.get("youtube_channel_name", "")
        ch.youtube_channel_id = f.get("youtube_channel_id", "")
        ch.publish_visibility = f.get("publish_visibility", "public")
        # LLM
        ch.llm_model = f.get("llm_model", ch.llm_model)
        ch.llm_base_url = f.get("llm_base_url", ch.llm_base_url)
        # Images
        ch.image_provider = f.get("image_provider", ch.image_provider)
        ch.image_model = f.get("image_model", ch.image_model)
        ch.image_aspect_ratio = f.get("image_aspect_ratio", ch.image_aspect_ratio)
        # TTS
        ch.tts_voice = f.get("tts_voice", ch.tts_voice)
        ch.tts_rate = f.get("tts_rate", ch.tts_rate)
        ch.tts_pitch = f.get("tts_pitch", ch.tts_pitch)
        ch.tts_use_ssml = "tts_use_ssml" in f
        # Music
        ch.music_volume = float(f.get("music_volume", 0.25))
        ch.music_style = f.get("music_style", ch.music_style)
        # Overlay
        ch.overlay_enabled = "overlay_enabled" in f
        ch.overlay_opacity = float(f.get("overlay_opacity", 0.3))
        ch.overlay_blend = f.get("overlay_blend", ch.overlay_blend)
        # Subtitles
        ch.subtitle_color = f.get("subtitle_color", ch.subtitle_color)
        ch.subtitle_stroke_color = f.get("subtitle_stroke_color", ch.subtitle_stroke_color)
        ch.subtitle_stroke_width = int(f.get("subtitle_stroke_width", 4))
        ch.subtitle_size = int(f.get("subtitle_size", 80))
        ch.subtitle_position_y = float(f.get("subtitle_position_y", 0.78))
        # Animation
        ch.animation_enabled = "animation_enabled" in f
        ch.animation_max_pct = float(f.get("animation_max_pct", 40)) / 100.0
        ch.animation_steps = int(f.get("animation_steps", 20))
        # Video output
        ch.video_fps = int(f.get("video_fps", 30))
        ch.video_duration_target = int(f.get("video_duration_target", 50))
        ch.video_bitrate = f.get("video_bitrate", "10M")
        # Schedule
        ch.schedule_start = f.get("schedule_start", "22:00")
        ch.schedule_end = f.get("schedule_end", "07:00")
        ch.schedule_timezone = f.get("schedule_timezone", "Europe/Madrid")

        db.session.commit()
        return redirect(url_for("channel_detail", channel_id=ch.id))
    return render_template("channel_form.html", channel=ch)


@app.route("/channel/<int:channel_id>/pipeline")
def channel_pipeline(channel_id):
    ch = Channel.query.get_or_404(channel_id)
    assets = Asset.query.filter_by(channel_id=channel_id).all()
    return render_template("pipeline_editor.html", channel=ch, assets=assets)


@app.route("/channel/<int:channel_id>/pipeline/save", methods=["POST"])
def channel_pipeline_save(channel_id):
    ch = Channel.query.get_or_404(channel_id)
    f = request.form
    ch.llm_model = f.get("llm_model", ch.llm_model)
    ch.llm_base_url = f.get("llm_base_url", ch.llm_base_url)
    ch.video_duration_target = int(f.get("video_duration_target", 50))
    ch.image_provider = f.get("image_provider", ch.image_provider)
    ch.image_model = f.get("image_model", ch.image_model)
    ch.image_aspect_ratio = f.get("image_aspect_ratio", ch.image_aspect_ratio)
    ch.animation_enabled = "animation_enabled" in f
    ch.animation_max_pct = float(f.get("animation_max_pct", 40)) / 100.0
    ch.animation_steps = int(f.get("animation_steps", 20))
    ch.tts_voice = f.get("tts_voice", ch.tts_voice)
    ch.tts_rate = f.get("tts_rate", ch.tts_rate)
    ch.tts_pitch = f.get("tts_pitch", ch.tts_pitch)
    ch.tts_use_ssml = "tts_use_ssml" in f
    ch.music_style = f.get("music_style", ch.music_style)
    ch.music_volume = float(f.get("music_volume", 0.25))
    ch.subtitle_color = f.get("subtitle_color", ch.subtitle_color)
    ch.subtitle_stroke_color = f.get("subtitle_stroke_color", ch.subtitle_stroke_color)
    ch.subtitle_stroke_width = int(f.get("subtitle_stroke_width", 4))
    ch.subtitle_size = int(f.get("subtitle_size", 80))
    ch.subtitle_position_y = float(f.get("subtitle_position_y", 0.78))
    ch.overlay_enabled = "overlay_enabled" in f
    ch.overlay_opacity = float(f.get("overlay_opacity", 0.3))
    ch.overlay_blend = f.get("overlay_blend", ch.overlay_blend)
    ch.video_fps = int(f.get("video_fps", 30))
    ch.video_bitrate = f.get("video_bitrate", "10M")
    db.session.commit()
    return redirect(url_for("channel_pipeline", channel_id=ch.id))


# ── Video routes ────────────────────────────────────────────────────────

@app.route("/channel/<int:channel_id>/video/new", methods=["POST"])
def video_new(channel_id):
    ch = Channel.query.get_or_404(channel_id)
    topic = request.form.get("topic", "").strip()
    if not topic:
        return redirect(url_for("channel_detail", channel_id=channel_id))

    video = Video(channel_id=channel_id, topic=topic, status="idea")
    db.session.add(video)
    db.session.commit()
    return redirect(url_for("channel_detail", channel_id=channel_id))


@app.route("/video/<int:video_id>")
def video_detail(video_id):
    video = Video.query.get_or_404(video_id)
    stats = VideoStat.query.filter_by(video_id=video_id).order_by(VideoStat.date.asc()).all()
    script = json.loads(video.script_json) if video.script_json else None
    alt_titles = json.loads(video.alt_titles_json) if video.alt_titles_json else []
    tweets = json.loads(video.tweets_json) if video.tweets_json else []
    return render_template("video_detail.html", video=video, stats=stats, script=script,
                           alt_titles=alt_titles, tweets=tweets)


@app.route("/api/video/<int:video_id>/generate", methods=["POST"])
def api_video_generate(video_id):
    video = Video.query.get_or_404(video_id)
    channel = Channel.query.get_or_404(video.channel_id)
    video.status = "generating"
    db.session.commit()

    import threading
    from bridge import run_pipeline_for_video, channel_to_config

    config = channel_to_config(channel)
    video_data = {"id": video.id, "topic": video.topic}
    channel_data = {"id": channel.id, "name": channel.name, "animation_enabled": channel.animation_enabled}

    thread = threading.Thread(
        target=run_pipeline_for_video,
        args=(config, video_data, channel_data, app),
        daemon=True,
    )
    thread.start()

    return jsonify({"status": "generating", "video_id": video_id})


@app.route("/api/channel/<int:channel_id>/toggle-auto", methods=["POST"])
def api_toggle_auto(channel_id):
    ch = Channel.query.get_or_404(channel_id)
    ch.auto_enabled = not ch.auto_enabled
    db.session.commit()
    return jsonify({"auto_enabled": ch.auto_enabled, "channel": ch.name})


@app.route("/thumbnail/<int:video_id>")
def video_thumbnail(video_id):
    video = Video.query.get_or_404(video_id)
    if video.thumbnail_path and os.path.exists(video.thumbnail_path):
        directory = os.path.dirname(video.thumbnail_path)
        filename = os.path.basename(video.thumbnail_path)
        return send_from_directory(directory, filename, mimetype="image/jpeg")
    return "Thumbnail not found", 404


@app.route("/video-file/<int:video_id>")
def video_file(video_id):
    video = Video.query.get_or_404(video_id)
    if video.video_path and os.path.exists(video.video_path):
        directory = os.path.dirname(video.video_path)
        filename = os.path.basename(video.video_path)
        return send_from_directory(directory, filename, mimetype="video/mp4")
    return "Video not found", 404


@app.route("/api/video/<int:video_id>/reset", methods=["POST"])
def api_video_reset(video_id):
    video = Video.query.get_or_404(video_id)
    video.status = "idea"
    video.video_path = None
    video.output_dir = None
    video.script_json = None
    db.session.commit()
    return jsonify({"status": "idea", "video_id": video_id})


@app.route("/api/video/<int:video_id>/publish", methods=["POST"])
def api_video_publish(video_id):
    video = Video.query.get_or_404(video_id)
    channel = Channel.query.get_or_404(video.channel_id)

    if video.status != "ready":
        return jsonify({"error": "Video not ready"}), 400

    if not channel.firefox_profile:
        return jsonify({"error": "No Firefox profile configured for this channel"}), 400

    # Snapshot ORM values before thread (avoids detached session errors)
    _video_path = video.video_path
    _title = video.title or video.topic[:100]
    _description = video.description or video.topic
    _firefox_profile = channel.firefox_profile
    _yt_channel = channel.youtube_channel_name
    _visibility = channel.publish_visibility or "public"

    video.status = "publishing"
    db.session.commit()

    import threading
    import sqlite3 as _sql
    from publisher import upload_to_youtube
    from scheduler_status import log as slog

    _db_path = os.path.join(ROOT, "pipeline.db")

    def _publish():
        try:
            slog(f"Publishing: {_title[:50]}", "step", "Publisher", video_id)
            result = upload_to_youtube(
                video_path=_video_path,
                title=_title,
                description=_description,
                firefox_profile=_firefox_profile,
                youtube_channel_name=_yt_channel,
                visibility=_visibility,
                headless=True,
            )

            conn = _sql.connect(_db_path)
            if result["success"]:
                conn.execute(
                    "UPDATE video SET status='published', publish_date=?, video_url=? WHERE id=?",
                    (datetime.datetime.utcnow().isoformat(), result.get("url", ""), video_id)
                )
                slog(f"Published: {result.get('url', '')}", "success", "Publisher", video_id)
            else:
                conn.execute("UPDATE video SET status='ready' WHERE id=?", (video_id,))
                slog(f"Publish failed: {result.get('error', 'unknown')[:80]}", "error", "Publisher", video_id)
            conn.commit()
            conn.close()
        except Exception as e:
            slog(f"Publish thread error: {str(e)[:100]}", "error", "Publisher", video_id)
            try:
                conn = _sql.connect(_db_path)
                conn.execute("UPDATE video SET status='ready' WHERE id=?", (video_id,))
                conn.commit(); conn.close()
            except Exception:
                pass

    print(f"[PUBLISH] Creating thread for video {video_id}", flush=True)
    thread = threading.Thread(target=_publish)
    thread.start()
    print(f"[PUBLISH] Thread started: {thread.is_alive()}", flush=True)
    slog(f"Publish thread started for video {video_id}", "info", "Webapp", video_id)

    return jsonify({"status": "publishing", "video_id": video_id})


@app.route("/api/video/<int:video_id>/stats", methods=["POST"])
def api_video_stats(video_id):
    data = request.json
    stat = VideoStat(
        video_id=video_id,
        views=data.get("views", 0),
        likes=data.get("likes", 0),
        comments=data.get("comments", 0),
        watch_time_hours=data.get("watch_time_hours", 0),
        impressions=data.get("impressions", 0),
        ctr=data.get("ctr", 0),
    )
    db.session.add(stat)
    db.session.commit()
    return jsonify({"ok": True})


# ── Asset upload ────────────────────────────────────────────────────────

@app.route("/channel/<int:channel_id>/upload", methods=["POST"])
def asset_upload(channel_id):
    ch = Channel.query.get_or_404(channel_id)
    asset_type = request.form.get("asset_type", "shape")
    file = request.files.get("file")

    if not file:
        return redirect(url_for("channel_pipeline", channel_id=channel_id))

    type_dirs = {"shape": "shapes", "music": "music", "font": "fonts", "overlay": "shapes"}
    upload_dir = os.path.join(app.config["UPLOAD_FOLDER"], type_dirs.get(asset_type, "shapes"))
    os.makedirs(upload_dir, exist_ok=True)

    filename = f"{channel_id}_{file.filename}"
    filepath = os.path.join(upload_dir, filename)
    file.save(filepath)

    asset = Asset(
        channel_id=channel_id,
        type=asset_type,
        name=file.filename,
        file_path=filepath,
    )
    db.session.add(asset)
    db.session.commit()

    return redirect(url_for("channel_pipeline", channel_id=channel_id))


@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)


# ── Feature 2: A/B Title switch ─────────────────────────────────────────

@app.route("/api/video/<int:video_id>/switch-title", methods=["POST"])
def api_video_switch_title(video_id):
    video = Video.query.get_or_404(video_id)
    data = request.json or {}
    new_title = data.get("title", "").strip()
    if not new_title:
        return jsonify({"error": "title required"}), 400
    video.title = new_title[:200]
    db.session.commit()
    return jsonify({"ok": True, "title": video.title})


# ── Feature 3: Tweet generation ──────────────────────────────────────────

@app.route("/api/video/<int:video_id>/generate-tweets", methods=["POST"])
def api_generate_tweets(video_id):
    video = Video.query.get_or_404(video_id)
    channel = Channel.query.get_or_404(video.channel_id)

    try:
        import re as _re
        import ollama

        narration = ""
        if video.script_json:
            try:
                script_data = json.loads(video.script_json)
                narration = script_data.get("audio", {}).get("narration_text", "")[:500]
            except Exception:
                pass

        handle = ""
        if hasattr(channel, "twitter_handle") and channel.twitter_handle:
            handle = f"@{channel.twitter_handle.lstrip('@')}"

        prompt = f"""Generate 4 promotional tweets for this YouTube Shorts video.

Video title: "{video.title or video.topic}"
Channel niche: {channel.niche}
Narration excerpt: {narration or '(none)'}
{"Twitter handle: " + handle if handle else ""}

Rules:
- Each tweet max 240 characters
- Include 2-3 relevant hashtags per tweet
- Varied hooks: curiosity, shock value, question, call to action
- Mention the video/short topic compellingly
- {"Include the handle " + handle + " in at least one tweet" if handle else "No handle needed"}
Return ONLY a JSON array of 4 strings."""

        client = ollama.Client(host=channel.llm_base_url)
        resp = client.chat(model=channel.llm_model, messages=[{"role": "user", "content": prompt}])
        raw = resp["message"]["content"].strip()
        raw = _re.sub(r"^```json\s*", "", raw)
        raw = _re.sub(r"\s*```$", "", raw)

        try:
            tweets = json.loads(raw)
        except json.JSONDecodeError:
            match = _re.search(r"\[.*\]", raw, _re.DOTALL)
            tweets = json.loads(match.group()) if match else []

        if not isinstance(tweets, list):
            tweets = [str(tweets)]

        tweets = [str(t)[:280] for t in tweets[:4]]
        tweets_json_str = json.dumps(tweets)

        # Save to DB using sqlite3 directly (same pattern as bridge.py)
        import sqlite3 as _sqlite3
        conn = _sqlite3.connect(os.path.join(ROOT, "pipeline.db"))
        conn.execute("UPDATE video SET tweets_json = ? WHERE id = ?", (tweets_json_str, video_id))
        conn.commit()
        conn.close()

        return jsonify({"ok": True, "tweets": tweets})

    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── Feature 4: Trends ────────────────────────────────────────────────────

@app.route("/trends")
def trends_page():
    channels = Channel.query.all()
    return render_template("trends.html", channels=channels)


@app.route("/api/trends")
def api_trends():
    try:
        import urllib.request
        import re as _re

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        }

        # Fetch YouTube Shorts trending page
        req = urllib.request.Request(
            "https://www.youtube.com/shorts",
            headers=headers
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            html = resp.read().decode("utf-8", errors="replace")

        # Extract video titles from ytInitialData
        titles = []
        # Pattern: "title":{"runs":[{"text":"..."}]}
        matches = _re.findall(
            r'"title"\s*:\s*\{"runs"\s*:\s*\[\{"text"\s*:\s*"([^"]{5,120})"\}',
            html
        )
        seen = set()
        for t in matches:
            clean = t.strip()
            if clean and clean not in seen and len(clean) > 8:
                seen.add(clean)
                titles.append(clean)
            if len(titles) >= 20:
                break

        # Fallback: grab simpleText titles
        if len(titles) < 5:
            matches2 = _re.findall(r'"simpleText"\s*:\s*"([^"]{10,100})"', html)
            for t in matches2:
                clean = t.strip()
                if clean and clean not in seen:
                    seen.add(clean)
                    titles.append(clean)
                if len(titles) >= 20:
                    break

        return jsonify({"trends": titles[:20], "source": "YouTube Shorts"})

    except Exception as e:
        return jsonify({"error": str(e), "trends": []}), 500


@app.route("/api/trends/generate-idea", methods=["POST"])
def api_trends_generate_idea():
    data = request.json or {}
    trend = data.get("trend", "").strip()
    channel_id = data.get("channel_id")

    if not trend or not channel_id:
        return jsonify({"error": "trend and channel_id required"}), 400

    channel = Channel.query.get_or_404(channel_id)

    try:
        import re as _re
        import ollama

        prompt = f"""You create viral YouTube Shorts ideas.

Channel niche: "{channel.niche}"
Current YouTube trend: "{trend}"

Generate ONE specific, clickbait-worthy video idea that combines this trend with the channel's niche.
Make it a specific topic (not generic), curiosity-gap style, under 120 characters.
Language: {channel.language}
Return ONLY the topic string, no explanation, no quotes."""

        client = ollama.Client(host=channel.llm_base_url)
        resp = client.chat(model=channel.llm_model, messages=[{"role": "user", "content": prompt}])
        idea = resp["message"]["content"].strip().strip('"').strip("'")[:200]

        # Create the video idea
        video = Video(channel_id=channel.id, topic=idea, status="idea")
        db.session.add(video)
        db.session.commit()

        return jsonify({"ok": True, "idea": idea, "video_id": video.id})

    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── API for bulk idea generation ────────────────────────────────────────

@app.route("/api/channel/<int:channel_id>/generate-ideas", methods=["POST"])
def api_generate_ideas(channel_id):
    ch = Channel.query.get_or_404(channel_id)
    count = request.json.get("count", 5) if request.json else 5

    try:
        import re as _re
        import ollama

        # Get top performers for smart generation
        top_videos = (
            db.session.query(Video, VideoStat)
            .join(VideoStat, Video.id == VideoStat.video_id)
            .filter(Video.channel_id == channel_id, Video.status == "published")
            .order_by(VideoStat.views.desc())
            .limit(5)
            .all()
        )

        existing = [v.topic for v in Video.query.filter_by(channel_id=channel_id).order_by(Video.created_at.desc()).limit(100).all()]

        if top_videos:
            top_section = "\n".join(f'  - "{v.topic}" ({s.views} views)' for v, s in top_videos)
            prompt = f"""You are a viral content strategist for a YouTube Shorts channel about "{ch.niche}".

TOP PERFORMING VIDEOS:
{top_section}

Generate {count} new ideas: 60% inspired by the winners (same themes, deeper angles, part 2s), 40% fresh experiments.
Do NOT repeat: {existing[:30]}
Language: {ch.language}
Return ONLY a JSON array of strings."""
        else:
            prompt = f"""Generate {count} viral YouTube Shorts ideas about "{ch.niche}".
Specific, clickbait-worthy, curiosity gaps. Language: {ch.language}.
Do NOT repeat: {existing[:30]}
Return ONLY a JSON array of strings."""

        client = ollama.Client(host=ch.llm_base_url)
        resp = client.chat(model=ch.llm_model, messages=[{"role": "user", "content": prompt}])
        raw = resp["message"]["content"].strip()
        raw = _re.sub(r"^```json\s*", "", raw)
        raw = _re.sub(r"\s*```$", "", raw)

        try:
            ideas = json.loads(raw)
        except json.JSONDecodeError:
            match = _re.search(r"\[.*\]", raw, _re.DOTALL)
            ideas = json.loads(match.group()) if match else []

        if not isinstance(ideas, list):
            ideas = [ideas]

        existing_lower = {t.lower() for t in existing}
        created = []
        for topic in ideas:
            if str(topic).lower() not in existing_lower and len(created) < count:
                v = Video(channel_id=channel_id, topic=str(topic), status="idea")
                db.session.add(v)
                created.append(str(topic))
        db.session.commit()

        mode = "inspired by top performers" if top_videos else "exploration"
        return jsonify({"ideas": created, "mode": mode})

    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── Init ────────────────────────────────────────────────────────────────

@app.context_processor
def inject_sidebar():
    return {"sidebar_channels": Channel.query.all()}


with app.app_context():
    db.create_all()

    # Ensure new columns exist (safe migration for existing DBs)
    import sqlite3 as _sqlite3
    _db_path = os.path.join(ROOT, "pipeline.db")
    _conn = _sqlite3.connect(_db_path)
    _migrations = [
        ("video", "alt_titles_json", "TEXT"),
        ("video", "tweets_json", "TEXT"),
        ("channel", "twitter_enabled", "BOOLEAN DEFAULT 0"),
        ("channel", "twitter_handle", "VARCHAR(100) DEFAULT ''"),
    ]
    for _table, _col, _coltype in _migrations:
        try:
            _conn.execute(f"ALTER TABLE {_table} ADD COLUMN {_col} {_coltype}")
            _conn.commit()
        except Exception:
            pass
    _conn.close()

if __name__ == "__main__":
    import sys
    port = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 5000
    app.run(debug=False, host="0.0.0.0", port=port, threaded=True, use_reloader=False)
