from flask import Blueprint, render_template, request, redirect, url_for, send_from_directory, flash, jsonify, current_app
from sqlalchemy import func
from models import db, Video, Comment, Subscriber, ContactMessage, VideoWatchEvent
from werkzeug.utils import secure_filename
import os

main_bp = Blueprint("main", __name__)

ALLOWED_EXTENSIONS = {"mp4", "webm", "ogg", "mov", "mkv"}

def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

def get_client_country():
    # Works if you’re behind Cloudflare; else Unknown
    return request.headers.get("CF-IPCountry", "Unknown")

@main_bp.app_context_processor
def inject_categories():
    cats = db.session.query(Video.category).distinct().all()
    return {"categories_list": [c[0] for c in cats]}

# Home
@main_bp.route("/")
def home():
    videos = Video.query.order_by(Video.upload_date.desc()).limit(12).all()
    return render_template("home.html", videos=videos)

# Upload (public or keep only /admin)
@main_bp.route("/upload", methods=["GET", "POST"])
def upload():
    if request.method == "POST":
        file = request.files.get("file")
        title = request.form.get("title", "Untitled").strip()
        category = request.form.get("category", "General").strip()

        if not file or not allowed_file(file.filename):
            flash("File missing or type not allowed", "danger")
            return redirect(url_for("main.upload"))

        filename = secure_filename(file.filename)
        os.makedirs(current_app.config["UPLOAD_FOLDER"], exist_ok=True)
        file.save(os.path.join(current_app.config["UPLOAD_FOLDER"], filename))

        db.session.add(Video(title=title, filename=filename, category=category))
        db.session.commit()
        flash("Upload successful", "success")
        return redirect(url_for("main.home"))
    return render_template("upload.html")

@main_bp.route("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], filename)

# Watch
@main_bp.route("/watch/<int:video_id>")
def watch(video_id):
    video = Video.query.get_or_404(video_id)
    # increment view count each load
    video.views = (video.views or 0) + 1
    db.session.commit()

    related = (Video.query
               .filter(Video.category == video.category, Video.id != video.id)
               .order_by(Video.upload_date.desc()).limit(6).all())
    if len(related) < 6:
        remain = 6 - len(related)
        more = (Video.query.filter(Video.id != video.id)
                .order_by(Video.upload_date.desc()).limit(remain).all())
        related += more

    comments = Comment.query.filter_by(video_id=video.id).order_by(Comment.created_at.desc()).all()
    return render_template("watch.html", video=video, related_videos=related, comments=comments)

# AJAX comment
@main_bp.route("/add_comment_ajax/<int:video_id>", methods=["POST"])
def add_comment_ajax(video_id):
    user = request.form.get("username", "Anonymous").strip()
    text = request.form.get("comment", "").strip()
    if not text:
        return jsonify({"status": "danger", "message": "Comment cannot be empty!"})

    c = Comment(video_id=video_id, user=user, text=text)
    db.session.add(c)
    db.session.commit()

    return jsonify({
        "status": "success",
        "message": "Comment added successfully!",
        "comment": {
            "id": c.id, "user": c.user, "text": c.text,
            "created_at": c.created_at.strftime("%Y-%m-%d %H:%M")
        }
    })

# Category page
@main_bp.route("/category/<category>")
def category_page(category):
    videos = Video.query.filter_by(category=category).order_by(Video.upload_date.desc()).all()
    return render_template("category.html", videos=videos, category=category)

# Subscribe
@main_bp.route("/subscribe", methods=["POST"])
def subscribe():
    email = request.form.get("subscriber_email", "").strip().lower()
    if not email:
        flash("Email required", "danger"); return redirect(request.referrer or url_for("main.home"))
    if not Subscriber.query.filter_by(email=email).first():
        db.session.add(Subscriber(email=email)); db.session.commit()
    flash("Subscribed! Check your inbox for updates (if mail is configured).", "success")
    return redirect(request.referrer or url_for("main.home"))

# Contact
@main_bp.route("/contact", methods=["POST"])
def contact():
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip()
    message = request.form.get("message", "").strip()

    if not all([name, email, message]):
        flash("All fields are required.", "danger")
        return redirect(request.referrer or url_for("main.home"))

    db.session.add(ContactMessage(name=name, email=email, message=message))
    db.session.commit()

    # Optional: send email via Flask-Mail if configured
    try:
        from flask_mail import Mail, Message
        mail = Mail(current_app)
        if current_app.config.get("MAIL_SERVER"):
            msg = Message(subject="New Contact Message - MyFilmHub",
                          recipients=[current_app.config.get("MAIL_DEFAULT_SENDER")],
                          body=f"From: {name} <{email}>\n\n{message}")
            mail.send(msg)
    except Exception:
        pass

    flash("Message received! We’ll get back to you.", "success")
    return redirect(request.referrer or url_for("main.home"))

# Watch-time tracking (AJAX ping every ~10s)
@main_bp.route("/track_watch/<int:video_id>", methods=["POST"])
def track_watch(video_id):
    data = request.get_json(silent=True) or {}
    seconds = int(data.get("seconds", 0))
    age = data.get("age")
    if seconds > 0:
        db.session.add(VideoWatchEvent(
            video_id=video_id, seconds=seconds, country=get_client_country(), age=age
        ))
        db.session.commit()
    return jsonify({"status": "ok"})
