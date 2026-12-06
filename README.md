# My Downloader

Personal use-er jonno chhoto site. YouTube, Facebook, TikTok link theke audio (MP3) ba video (MP4) nambay.

Files: `app.py`, `index.html`, `requirements.txt`, `Dockerfile`, `README.md` (shob ek folder-e, kono sub-folder nai).

## Deploy (iPhone Safari theke)

### 1. GitHub-e code rakho
1. github.com e login koro, **New repository** > naam dao `my-downloader` > **Private** > Create.
2. **uploading an existing file** link e chap, ei 5 ta file select kore upload koro, **Commit changes**.

(Tomar SoundFlow repo-te eta rakhio na, notun repo-te rakho.)

### 2. Render-e chalao
1. render.com e GitHub diye sign up koro.
2. **New +** > **Web Service** > `my-downloader` repo select koro.
3. **Language: Docker** (auto detect hobe), **Instance Type: Free**.
4. **Environment Variables** e ekta add koro:
   - `ACCESS_PASSWORD` = tomar nijer ekta password (eta chhara keu tomar server use korte parbe na)
5. **Deploy**. 5-10 minute lagbe. Shesh hole Render ekta link dibe (`https://...onrender.com`).
6. Safari-te oi link khulo > password dao > video link paste koro > Download.
7. Safari-r Share button > **Add to Home Screen** korle app-er moto thakbe.

## Jodi YouTube-e "Sign in to confirm you're not a bot" error ashe
Eta hosting server-er IP block hoar karone hoy. Kaj kora na-o pare. Try korte paro:
1. Notun ekta YouTube account banao (nijer main account na, ban hoar jhuki thake).
2. Oi account diye login kore Chrome/Firefox-er "Get cookies.txt LOCALLY" extension diye `cookies.txt` export koro (iPhone-e eta kothin, PC lagbe).
3. cookies.txt-er puro text Render-e `YT_COOKIES` naam-er environment variable-e paste koro.

Facebook aar TikTok-e eta shachorachor lage na.

## Notes
- Render free plan-e kichukhon idle thakle server ghumay jay, prothom bar khulte 30-50 second lagbe.
- File gulo server-e 30 minute-er beshi thake na.
- Kichu din por YouTube kaj na korle Render-e **Manual Deploy > Clear build cache & deploy** koro, tahole notun yt-dlp install hoy.
- Shudhu nijer personal use-er jonno. YouTube-er ToS-e download anumodito na.
