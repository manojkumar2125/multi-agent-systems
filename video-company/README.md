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

## Step 5: Run it on GitHub Actions (laptop can be off)
1. Create a free account at https://github.com and install https://desktop.github.com
2. In GitHub Desktop: File > Add local repository > pick this `video-company` folder > "create a repository" >
   Create repository > **Publish repository**, and keep **"Keep this code private"** ticked.
   `.gitignore` keeps your `secrets` folder off GitHub. Never upload it any other way.
3. On github.com open the repository > Settings > Secrets and variables > Actions > New repository secret.
   Name: `ANTHROPIC_API_KEY`, value: your key.
4. Actions tab > **Daily movie video** > **Run workflow**. When it finishes, open the run and download
   `video-1` from Artifacts. It now also runs by itself every morning.
5. For automatic uploads: do Step 3 on your laptop, then add a second secret named `YOUTUBE_TOKEN`
   whose value is the full contents of `secrets/token_main.json`.
   In Google Cloud set the OAuth app to "In production" first, or the login expires after 7 days.

The workflow saves finished movies back to the repository. Before you edit `movies.txt` on your laptop,
click **Fetch origin / Pull** in GitHub Desktop. A red run means a video failed; the run summary says why.
If a public repository has no activity for 60 days GitHub pauses schedules; private ones are not affected.

## Auto-publish
With `publish_time: "18:00"` in `config.yaml`, every upload is private until that time, then YouTube makes it
public by itself. Set `publish_time: ""` to stay private. Google keeps uploads private (and may ignore the
schedule) until your API project passes their audit: apply at the YouTube API Services audit form.

## Cost and time report
Every video adds a row to `output/usage.csv` (seconds per step, tokens, web searches, dollars), and the main
head report shows each video's cost and its slowest step. Prices are in `config.yaml` (`prices:`). The dollar
figure is an estimate from token counts; your Claude billing page is the source of truth.

## Finance calendar (Canadian money topics)
`topics_finance.txt` holds one line per day: `date | topic | yes/no | optional ETF comparison`.
- `finance_short` makes that day's Short. It uploads to YouTube only when the line says `yes`; other days the
  video is built and listed as READY in the report, for you to post elsewhere.
- `finance_compare` runs only on days with a comparison and makes a longer video for YouTube.
- On days with no line, both do nothing. Test a future day for free: `python main.py demo --date 2027-01-04`
- Own channel: `python main.py login finance`. For GitHub, save `secrets/token_finance.json` as the secret
  `YOUTUBE_TOKEN_FINANCE`. Without that secret the daily run builds videos but does not upload.
- All other sectors are switched off in `config.yaml` (`enabled: false`).
- Scripts are education only and end with "This is education, not financial advice." Check every figure before a
  video goes public.
