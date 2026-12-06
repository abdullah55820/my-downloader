import hmac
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

PASSWORD = os.environ.get("ACCESS_PASSWORD", "")
ALLOWED_HOSTS = ("youtube.com", "youtu.be", "facebook.com", "fb.watch", "tiktok.com")
MAX_ACTIVE_JOBS = 2
JOB_TTL_SECONDS = 30 * 60
ANSI = re.compile(r"\x1b\[[0-9;]*m")

JOBS = {}
LOCK = threading.Lock()

# Optional: YouTube "confirm you're not a bot" error hole cookies diye kaj korano jay.
COOKIE_FILE = None
if os.environ.get("YT_COOKIES"):
    COOKIE_FILE = os.path.join(tempfile.gettempdir(), "cookies.txt")
    with open(COOKIE_FILE, "w", encoding="utf-8") as f:
        f.write(os.environ["YT_COOKIES"])


def key_ok(key):
    return bool(PASSWORD) and hmac.compare_digest(key or "", PASSWORD)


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
    job = JOBS[jid]

    def hook(d):
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                job["progress"] = min(99, int(d["downloaded_bytes"] * 100 / total))
        elif d["status"] == "finished":
            job["stage"] = "processing"

    opts = {
        "outtmpl": os.path.join(job["dir"], "%(title).80s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [hook],
    }
    if COOKIE_FILE:
        opts["cookiefile"] = COOKIE_FILE

    if mode == "audio":
        opts["format"] = "bestaudio/best"
        opts["postprocessors"] = [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
        ]
    else:
        q = quality
        # iPhone-e shorashori chole emon H.264/AAC MP4 age try kore
        opts["format"] = (
            f"bv*[height<={q}][vcodec^=avc1]+ba[ext=m4a]/"
            f"b[height<={q}][ext=mp4]/"
            f"bv*[height<={q}]+ba/b[height<={q}]/best"
        )
        opts["merge_output_format"] = "mp4"

    # YouTube bot-check erate: ekta ekta kore alada "client" diye try kore.
    # Onno site-e (Facebook, TikTok) ei setting kono kaj kore na.
    client_sets = [None]
    if "youtu" in url:
        client_sets = [
            ["android_vr"],
            ["tv_simply", "tv"],
            ["mweb"],
            ["web_safari"],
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
                if not ("Sign in" in text or "confirm you" in text or "not a bot" in text):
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
        if "confirm you" in msg or "not a bot" in msg or "Sign in" in msg:
            job["error"] = "YouTube is blocking this server. Try a Facebook or TikTok link."
        else:
            job["error"] = "Download failed. Check the link and try again."
        job["state"] = "error"


@app.get("/")
def index():
    return send_from_directory(app.root_path, "index.html")


@app.post("/api/start")
def start():
    if not PASSWORD:
        return jsonify(error="Server is not configured."), 500
    data = request.get_json(silent=True) or {}
    if not key_ok(data.get("key")):
        return jsonify(error="Wrong password."), 401

    url = (data.get("url") or "").strip()
    mode = "audio" if data.get("mode") == "audio" else "video"
    try:
        quality = int(data.get("quality") or 720)
    except (TypeError, ValueError):
        quality = 720
    if quality not in (360, 480, 720, 1080):
        quality = 720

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
    if not key_ok(request.args.get("k")):
        return jsonify(error="Wrong password."), 401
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
    if not key_ok(request.args.get("k")):
        return "Wrong password.", 401
    job = JOBS.get(jid)
    if not job or job["state"] != "done":
        return "File not available.", 404
    return send_file(job["file"], as_attachment=True, download_name=job["name"])


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
