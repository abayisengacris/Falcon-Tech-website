from flask import Blueprint, render_template, request, redirect, url_for, session, flash, current_app
from flask import jsonify
from sqlalchemy import func
from werkzeug.utils import secure_filename
from models import db, Admin, Video, Subscriber, ContactMessage, Comment, VideoWatchEvent
from functools import wraps
import os

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

# ---------- helpers ----------
def admin_login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get("admin_id"):
            return redirect(url_for("admin.login"))
        return f(*args, **kwargs)
    return wrapper

ALLOWED_EXTENSIONS = {"mp4", "webm", "ogg", "mov", "mkv"}

def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

# ---------- auth ----------
@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()
        admin = Admin.query.filter_by(username=username).first()
        if admin and admin.check_password(password):
            session["admin_id"] = admin.id
            session.permanent = True
            return redirect(url_for("admin.dashboard"))
        flash("Invalid credentials", "danger")
    return render_template("admin_login.html")

@admin_bp.route("/logout")
@admin_login_required
def logout():
    session.pop("admin_id", None)
    flash("Logged out", "info")
    return redirect(url_for("admin.login"))

# ---------- dashboard ----------
@admin_bp.route("/dashboard")
@admin_login_required
def dashboard():
    total_videos = db.session.query(func.count(Video.id)).scalar() or 0
    total_subscribers = db.session.query(func.count(Subscriber.id)).scalar() or 0
    total_contacts = db.session.query(func.count(ContactMessage.id)).scalar() or 0
    total_comments = db.session.query(func.count(Comment.id)).scalar() or 0

    total_watch_seconds = db.session.query(func.coalesce(func.sum(VideoWatchEvent.seconds), 0)).scalar() or 0
    # views per day (count of events)
    events_per_day = (
        db.session.query(func.date(VideoWatchEvent.created_at), func.count(VideoWatchEvent.id))
        .group_by(func.date(VideoWatchEvent.created_at))
        .order_by(func.date(VideoWatchEvent.created_at))
        .all()
    )
    # top videos by watch time
    top_videos = (
        db.session.query(Video.title, func.coalesce(func.sum(VideoWatchEvent.seconds), 0))
        .join(VideoWatchEvent, Video.id == VideoWatchEvent.video_id)
        .group_by(Video.id)
        .order_by(func.sum(VideoWatchEvent.seconds).desc())
        .limit(5)
        .all()
    )
    # country split
    countries = (
        db.session.query(VideoWatchEvent.country, func.count(VideoWatchEvent.id))
        .group_by(VideoWatchEvent.country).all()
    )

    return render_template(
        "admin_dashboard.html",
        total_videos=total_videos,
        total_subscribers=total_subscribers,
        total_contacts=total_contacts,
        total_comments=total_comments,
        total_watch_seconds=total_watch_seconds,
        events_per_day=events_per_day,
        top_videos=top_videos,
        countries=countries,
    )

# ---------- videos ----------
@admin_bp.route("/videos")
@admin_login_required
def videos():
    all_videos = Video.query.order_by(Video.upload_date.desc()).all()
    return render_template("admin_videos.html", videos=all_videos)

@admin_bp.route("/videos/upload", methods=["POST"])
@admin_login_required
def upload_video_admin():
    file = request.files.get("file")
    title = request.form.get("title", "Untitled").strip()
    category = request.form.get("category", "General").strip()

    if not file or not allowed_file(file.filename):
        flash("File missing or type not allowed", "danger")
        return redirect(url_for("admin.videos"))

    filename = secure_filename(file.filename)
    filepath = os.path.join(current_app.config["UPLOAD_FOLDER"], filename)
    os.makedirs(current_app.config["UPLOAD_FOLDER"], exist_ok=True)
    file.save(filepath)

    v = Video(title=title, filename=filename, category=category)
    db.session.add(v)
    db.session.commit()
    flash("Video uploaded", "success")
    return redirect(url_for("admin.videos"))

@admin_bp.route("/videos/delete/<int:video_id>", methods=["POST"])
@admin_login_required
def delete_video(video_id):
    v = Video.query.get_or_404(video_id)
    # delete file from disk (best-effort)
    try:
        os.remove(os.path.join(current_app.config["UPLOAD_FOLDER"], v.filename))
    except Exception:
        pass
    db.session.delete(v)
    db.session.commit()
    flash("Video deleted", "success")
    return redirect(url_for("admin.videos"))

# ---------- subscribers & users ----------
@admin_bp.route("/subscribers")
@admin_login_required
def subscribers():
    subs = Subscriber.query.order_by(Subscriber.subscribed_at.desc()).all()
    return render_template("admin_subscribers.html", subscribers=subs)
