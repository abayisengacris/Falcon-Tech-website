import os
import sqlite3
from pathlib import Path
from flask import Flask, render_template, request, redirect, url_for, send_from_directory, flash, session, jsonify
from flask_mail import Mail, Message
import datetime
from collections import defaultdict

# ---------------- Setup ----------------
app = Flask(__name__)
app.secret_key = "supersecretkey"  # Needed for sessions and flash messages

UPLOAD_FOLDER = "uploads"
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

DB_FILE = Path("videos.db")
ALLOWED_EXTENSIONS = {"mp4", "webm", "ogg", "mov", "mkv"}

# ---------------- Flask-Mail Config ----------------
app.config.update(
    MAIL_SERVER='smtp.gmail.com',
    MAIL_PORT=587,
    MAIL_USE_TLS=True,
    MAIL_USERNAME="your_email@gmail.com",
    MAIL_PASSWORD="your_email_password_or_app_password",
    MAIL_DEFAULT_SENDER="your_email@gmail.com"
)
mail = Mail(app)

# ---------------- Admin Credentials ----------------
ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "admin123"

# ---------------- Helper Functions ----------------
def allowed_filename(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()

    # Videos table
    c.execute('''
        CREATE TABLE IF NOT EXISTS videos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            filename TEXT NOT NULL,
            category TEXT NOT NULL,
            watch_seconds INTEGER DEFAULT 0,
            country TEXT DEFAULT 'Unknown',
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Comments table
    c.execute('''
        CREATE TABLE IF NOT EXISTS comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            video_id INTEGER NOT NULL,
            user TEXT NOT NULL,
            text TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(video_id) REFERENCES videos(id)
        )
    ''')

    # Subscribers table
    c.execute('''
        CREATE TABLE IF NOT EXISTS subscribers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE,
            subscribed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Ensure missing columns exist in videos table
    c.execute("PRAGMA table_info(videos)")
    existing_cols = [row[1] for row in c.fetchall()]

    if "watch_seconds" not in existing_cols:
        c.execute("ALTER TABLE videos ADD COLUMN watch_seconds INTEGER DEFAULT 0")
    if "country" not in existing_cols:
        c.execute("ALTER TABLE videos ADD COLUMN country TEXT DEFAULT 'Unknown'")

    conn.commit()
    conn.close()

init_db()

# ---------------- Home Page ----------------
@app.route('/')
def home():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("SELECT * FROM videos ORDER BY uploaded_at DESC")
    videos = c.fetchall()
    conn.close()

    # Group videos by category
    categorized_videos = defaultdict(list)
    for video in videos:
        categorized_videos[video['category']].append(video)
    return render_template("home.html", categorized_videos=dict(categorized_videos))

# ---------------- Upload Page ----------------
@app.route('/upload', methods=['GET', 'POST'])
def upload_file():
    if 'admin_logged_in' not in session:
        flash("Please login as admin to upload videos.", "danger")
        return redirect(url_for('admin_login'))

    if request.method == "POST":
        file = request.files.get('file')
        title = request.form.get('title', 'Untitled')
        category = request.form.get('category', 'General')

        if not file:
            flash("No file selected!", "danger")
            return redirect(request.url)
        if not allowed_filename(file.filename):
            flash("File type not allowed!", "danger")
            return redirect(request.url)

        filepath = os.path.join(app.config['UPLOAD_FOLDER'], file.filename)
        file.save(filepath)

        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute(
            "INSERT INTO videos (title, filename, category) VALUES (?, ?, ?)",
            (title, file.filename, category)
        )
        conn.commit()
        conn.close()

        flash("Video uploaded successfully!", "success")
        return redirect(url_for('home'))

    return render_template("upload.html")

# ---------------- Watch Video ----------------
@app.route("/watch/<int:video_id>")
def watch(video_id):
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("SELECT * FROM videos WHERE id=?", (video_id,))
    video = c.fetchone()
    if not video:
        conn.close()
        return "Video not found", 404

    # Related videos (same category first)
    c.execute("SELECT * FROM videos WHERE category=? AND id!=? LIMIT 6", (video['category'], video_id))
    related_videos = c.fetchall()
    if len(related_videos) < 6:
        remaining = 6 - len(related_videos)
        exclude_ids = [video_id] + [rv['id'] for rv in related_videos]
        placeholders = ','.join(['?'] * len(exclude_ids))
        c.execute(f"SELECT * FROM videos WHERE id NOT IN ({placeholders}) LIMIT ?", (*exclude_ids, remaining))
        related_videos += c.fetchall()

    # Add URLs for related videos
    related_videos = [
        {"id": v["id"], "title": v["title"], "url": url_for("uploaded_file", filename=v["filename"])}
        for v in related_videos
    ]

    c.execute("SELECT * FROM comments WHERE video_id=? ORDER BY created_at DESC", (video_id,))
    comments = c.fetchall()
    conn.close()

    return render_template("watch.html", video=video, related_videos=related_videos, comments=comments)

# ---------------- Add Comment ----------------
@app.route("/add_comment/<int:video_id>", methods=["POST"])
def add_comment(video_id):
    user = "Anonymous"
    text = request.form.get("comment", "").strip()
    if not text:
        return jsonify({"status": "error", "message": "Comment cannot be empty!"})

    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute(
        "INSERT INTO comments (video_id, user, text, created_at) VALUES (?, ?, ?, ?)",
        (video_id, user, text, datetime.datetime.now())
    )
    conn.commit()
    conn.close()

    return jsonify({"status": "success", "message": "Comment added!", "user": user, "text": text})

# ---------------- Category Page ----------------
@app.route('/category/<category>')
def category_page(category):
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("SELECT * FROM videos WHERE category=?", (category,))
    videos = c.fetchall()
    conn.close()
    return render_template("category.html", videos=videos, category=category)

# ---------------- Serve Uploads ----------------
@app.route('/uploads/<path:filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

# ---------------- Videos List Page ----------------
@app.route("/videos")
def list_videos():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("SELECT * FROM videos ORDER BY uploaded_at DESC")
    videos = c.fetchall()
    conn.close()
    return render_template("videos.html", videos=videos)

# ---------------- Contact Form ----------------
@app.route("/contact", methods=["POST"])
def contact():
    name = request.form.get("name")
    email = request.form.get("email")
    message = request.form.get("message")

    if not name or not email or not message:
        flash("All fields are required!", "danger")
        return redirect(url_for("home"))

    try:
        msg = Message(
            subject=f"New Contact Message from {name}",
            recipients=[app.config['MAIL_USERNAME']],
            body=f"From: {name} <{email}>\n\nMessage:\n{message}"
        )
        mail.send(msg)
        flash("Your message has been sent successfully!", "success")
    except Exception as e:
        flash(f"Error sending message: {e}", "danger")

    return redirect(url_for("home"))

# ---------------- Subscribe Form ----------------
@app.route("/subscribe", methods=["POST"])
def subscribe():
    email = request.form.get("email")
    if not email:
        flash("Email is required!", "danger")
        return redirect(url_for("home"))

    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("INSERT OR IGNORE INTO subscribers (email) VALUES (?)", (email,))
        conn.commit()
        conn.close()
        flash("Subscribed successfully! 🎉", "success")
    except Exception as e:
        flash(f"Error subscribing: {e}", "danger")

    return redirect(url_for("home"))

# ---------------- Admin Login ----------------
@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")
        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            session['admin_logged_in'] = True
            flash("Logged in successfully!", "success")
            return redirect(url_for("admin_dashboard"))
        else:
            flash("Invalid username or password!", "danger")
            return redirect(request.url)
    return render_template("admin_login.html")

# ---------------- Admin Logout ----------------
@app.route("/admin/logout")
def admin_logout():
    session.pop("admin_logged_in", None)
    flash("Logged out successfully!", "success")
    return redirect(url_for("home"))

# ---------------- Admin Dashboard ----------------
@app.route("/admin/dashboard")
def admin_dashboard():
    # Fetch actual stats from DB
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()

    c.execute("SELECT COUNT(*) FROM videos")
    total_videos = c.fetchone()[0]

    c.execute("SELECT COUNT(*) FROM subscribers")
    total_subscribers = c.fetchone()[0]

    c.execute("SELECT COUNT(*) FROM comments")
    total_comments = c.fetchone()[0]

    c.execute("SELECT SUM(watch_seconds) FROM videos")
    total_watch_seconds = c.fetchone()[0] or 0

    # Example chart data (replace with real queries if needed)
    events_per_day = [["2025-09-01", 12], ["2025-09-02", 8], ["2025-09-03", 15]]
    top_videos = [["Video 1", 1200], ["Video 2", 850], ["Video 3", 600]]
    countries = [["Rwanda", 120], ["Kenya", 80], ["Uganda", 60]]

    conn.close()

    return render_template(
        "admin_dashboard.html",
        total_videos=total_videos,
        total_subscribers=total_subscribers,
        total_comments=total_comments,
        total_watch_seconds=total_watch_seconds,
        events_per_day=events_per_day,
        top_videos=top_videos,
        countries=countries
    )

# ---------------- Run App ----------------
if __name__ == "__main__":
    app.run(debug=True)
