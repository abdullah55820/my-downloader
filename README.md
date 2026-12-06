# Downloader

Small personal site. Paste a YouTube, Facebook or TikTok link and get audio (MP3, up to 320 kbps) or video (MP4 up to 1080p, MKV for 1440p and 4K).

Files: `app.py`, `index.html`, `requirements.txt`, `Dockerfile`, `README.md` (all in the repository root).

## Deploy on Render
1. Push these files to a GitHub repository.
2. Render: New + > Web Service > select the repository.
3. Language: Docker. Instance type: Free.
4. Deploy. No environment variables are required.

## Optional
- `YT_COOKIES`: contents of a YouTube cookies.txt file, may help if YouTube blocks the server.

## Notes
- There is no password. Anyone with the link can use the site, so keep the link private.
- 1440p and 4K files are MKV (VP9/AV1). iPhone Photos cannot play them; use VLC.
- Free instances sleep when idle; the first load can take 30-50 seconds.
- For personal use only. Downloading may violate the terms of the source site.
