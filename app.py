import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from urllib.parse import urlparse

import yt_dlp
from flask import Flask, jsonify, request, send_file, send_from_directory

app = Flask(__name__)

ALLOWED_HOSTS = ("youtube.com", "youtu.be", "facebook.com", "fb.watch", "tiktok.com")
VIDEO_QUALITIES = (360, 480, 720, 1080, 1440, 2160)
AUDIO_BITRATES = (128, 192, 256, 320)
MAX_ACTIVE_JOBS = 2
JOB_TTL_SECONDS = 30 * 60
ANSI = re.compile(r"\x1b\[[0-9;]*m")

JOBS = {}
LOCK = threading.Lock()

def load_cookie_text():
    """YouTube cookies (Netscape format) from the YT_COOKIES variable or a Render secret file."""
    text = os.environ.get("YT_COOKIES", "")
    secret = "/etc/secrets/cookies.txt"
    if not text.strip() and os.path.exists(secret):
        with open(secret, encoding="utf-8") as f:
            text = f.read()
    if "\n" not in text and "\\n" in text:
        text = text.replace("\\n", "\n")
    lines = []
    for line in text.replace("\r", "").split("\n"):
        is_comment = line.startswith("#") and not line.startswith("#HttpOnly_")
        if line.strip() and not is_comment:
            # Pasting can turn tabs into spaces; cookie files need 7 tab-separated fields.
            parts = line.split("\t") if "\t" in line else line.split(None, 6)
            if len(parts) == 7:
                # Python's cookie parser requires this flag to match the leading dot.
                domain = parts[0].replace("#HttpOnly_", "", 1)
                parts[1] = "TRUE" if domain.startswith(".") else "FALSE"
                line = "\t".join(parts)
        lines.append(line)
    return "\n".join(lines).strip()


COOKIE_FILE = None
_cookie_text = load_cookie_text()
if _cookie_text:
    # yt-dlp rewrites the cookie file, so it must live in a writable place.
    COOKIE_FILE = os.path.join(tempfile.gettempdir(), "cookies.txt")
    with open(COOKIE_FILE, "w", encoding="utf-8") as f:
        f.write(_cookie_text + "\n")


class LogToStdout:
    """Send yt-dlp warnings and errors to the server log so failures can be diagnosed."""

    def __init__(self):
        self.blocked = False  # YouTube refused this server's IP

    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        text = ANSI.sub("", str(msg))
        if "HTTP Error 403" in text or "Only images are available" in text:
            self.blocked = True
        print("yt-dlp warning:", text[:500], flush=True)

    def error(self, msg):
        print("yt-dlp error:", ANSI.sub("", str(msg))[:500], flush=True)


def host_ok(url):
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return any(host == d or host.endswith("." + d) for d in ALLOWED_HOSTS)


def cleanup_old_jobs():
    now = time.time()
    with LOCK:
        old = [j for j, v in JOBS.items() if now - v["created"] > JOB_TTL_SECONDS]
        for j in old:
            shutil.rmtree(JOBS[j]["dir"], ignore_errors=True)
            del JOBS[j]


def run_job(jid, url, mode, quality):
    """quality = max video height for video, or MP3 bitrate (kbps) for audio."""
    job = JOBS[jid]

    def hook(d):
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                job["progress"] = min(99, int(d["downloaded_bytes"] * 100 / total))
        elif d["status"] == "finished":
            job["stage"] = "processing"

    log = LogToStdout()
    opts = {
        "outtmpl": os.path.join(job["dir"], "%(title).80s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "logger": log,
        "progress_hooks": [hook],
    }
    if COOKIE_FILE:
        opts["cookiefile"] = COOKIE_FILE

    if mode == "audio":
        opts["format"] = "bestaudio/best"
        opts["postprocessors"] = [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": str(quality)}
        ]
    elif quality <= 1080:
        # H.264/AAC MP4 first: plays directly on iPhone
        opts["format"] = (
            f"bv*[height<={quality}][vcodec^=avc1]+ba[ext=m4a]/"
            f"b[height<={quality}][ext=mp4]/"
            f"bv*[height<={quality}]+ba/b[height<={quality}]/best"
        )
        opts["merge_output_format"] = "mp4"
    else:
        # 1440p / 4K are VP9 or AV1 on YouTube, so the file is MKV (play it with VLC)
        opts["format"] = f"bv*[height<={quality}]+ba/b[height<={quality}]/best"
        opts["merge_output_format"] = "mkv"

    # Try several YouTube clients one by one to get around the bot check.
    client_sets = [None]
    if "youtu" in url:
        # None = yt-dlp defaults, which work best when cookies are loaded
        client_sets = [
            None,
            ["web_safari"],
            ["mweb"],
            ["tv"],
            ["android_vr"],
        ]

    try:
        last_err = None
        for clients in client_sets:
            attempt = dict(opts)
            if clients:
                attempt["extractor_args"] = {"youtube": {"player_client": clients}}
            try:
                job["progress"] = 0
                with yt_dlp.YoutubeDL(attempt) as ydl:
                    ydl.download([url])
                last_err = None
                break
            except Exception as e:  # noqa: BLE001
                last_err = e
                text = str(e)
                retry = (
                    "Sign in" in text
                    or "confirm you" in text
                    or "not a bot" in text
                    or "format is not available" in text
                )
                # An IP block affects every client, so do not waste a minute retrying.
                if not retry or log.blocked:
                    break
        if last_err:
            raise last_err
        files = [f for f in os.listdir(job["dir"]) if not f.endswith(".part")]
        if not files:
            raise RuntimeError("File not found.")
        job["file"] = os.path.join(job["dir"], files[0])
        job["name"] = files[0]
        job["progress"] = 100
        job["state"] = "done"
    except Exception as e:  # noqa: BLE001
        msg = ANSI.sub("", str(e)).strip()
        print("download failed:", msg[-600:], flush=True)
        if log.blocked or "confirm you" in msg or "not a bot" in msg or "Sign in" in msg:
            job["error"] = "YouTube is blocked on this server. Facebook and TikTok links work."
        else:
            job["error"] = "Download failed. Check the link and try again."
        job["state"] = "error"


@app.get("/")
def index():
    return send_from_directory(app.root_path, "index.html")


@app.post("/api/start")
def start():
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()
    mode = "audio" if data.get("mode") == "audio" else "video"
    try:
        quality = int(data.get("quality") or 0)
    except (TypeError, ValueError):
        quality = 0
    if mode == "audio":
        if quality not in AUDIO_BITRATES:
            quality = 320
    elif quality not in VIDEO_QUALITIES:
        quality = 1080

    if not host_ok(url):
        return jsonify(error="Unsupported link."), 400

    cleanup_old_jobs()
    with LOCK:
        active = sum(1 for v in JOBS.values() if v["state"] == "running")
        if active >= MAX_ACTIVE_JOBS:
            return jsonify(error="Server busy. Try again shortly."), 429
        jid = uuid.uuid4().hex
        JOBS[jid] = {
            "state": "running",
            "stage": "downloading",
            "progress": 0,
            "created": time.time(),
            "dir": tempfile.mkdtemp(prefix="dl_"),
        }
    threading.Thread(target=run_job, args=(jid, url, mode, quality), daemon=True).start()
    return jsonify(id=jid)


@app.get("/api/status/<jid>")
def status(jid):
    job = JOBS.get(jid)
    if not job:
        return jsonify(error="Session expired. Try again."), 404
    return jsonify(
        state=job["state"],
        stage=job["stage"],
        progress=job["progress"],
        error=job.get("error"),
        name=job.get("name"),
    )


@app.get("/api/file/<jid>")
def file(jid):
    job = JOBS.get(jid)
    if not job or job["state"] != "done":
        return "File not available.", 404
    return send_file(job["file"], as_attachment=True, download_name=job["name"])


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
