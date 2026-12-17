# Multi-agent video company

One YouTube channel. Out of the box it makes one 60-second movie story video a day from `movies.txt`.
The other sectors are included but switched off (`enabled` in `config.yaml`). Each sector runs: research > review > script > edit > post.
The main head then checks YouTube and writes `output/<date>/report.md`.

| File | Who it is |
|---|---|
| `company/agents.py` | Researcher, reviewer, scripter (Claude) |
| `company/editor.py` | Editor (voiceover + captions + MP4) |
| `company/poster.py` | Poster (YouTube upload) |
| `company/heads.py` | Sector heads and main head |
| `config.yaml` | Sectors, topics, length, voice, channel. Edit this to add a sector. |

## Step 1: Try it for free (5 minutes)
Install Python 3.10+ and FFmpeg (Mac: `brew install ffmpeg`, Windows: `winget install ffmpeg`), then:

    pip install -r requirements.txt
    python main.py demo

This makes a silent placeholder video in `output/demo/`. No keys, no uploads.

## Step 2: Make a real video
1. Get an API key at https://platform.claude.com (paid per use, web search costs extra).
2. Set it. Mac: `export ANTHROPIC_API_KEY=...`  Windows PowerShell: `$env:ANTHROPIC_API_KEY="..."`
3. Make one video: `python main.py run `
4. Watch `output/<today>/cinema_short/video.mp4`.

Voiceover uses edge-tts, which is free but unofficial. Swap it in `editor.voice()` for a
licensed service before you monetize.

## Step 3: Connect YouTube
1. In https://console.cloud.google.com create a project and enable **YouTube Data API v3**.
2. Create an OAuth client of type **Desktop app**, download the JSON, save it as `secrets/client_secret.json`
   (create the `secrets` folder). Add your Google account as a test user.
3. Connect your channel:

       python main.py login main

4. Upload: `python main.py run --upload`

Notes: Google locks uploads from unaudited API projects to private until the project passes
their audit. While the OAuth app is in "Testing", logins expire after 7 days.
Default API quotas may also limit uploads per day.

## Step 4: Run it every day
- Daily run: `python main.py run --upload`
- Re-check and re-print the main head report: `python main.py report`

Running `run` again on the same day skips sectors that are done and retries failed ones.
On a Mac or Linux server, `crontab -e` and add (the machine must be on; put your paths and key in):

    0 7 * * * cd /path/to/video-company && ANTHROPIC_API_KEY=... python3 main.py run --upload >> run.log 2>&1

## Before you publish
- Videos use text cards and voiceover only. Do not add movie clips or match footage you have no rights to.
- Watch every video before making it public. The reviewer agent reduces mistakes but can miss them.
- Uploads are flagged as AI/synthetic media. Keep `privacy: private` until you trust a sector.
