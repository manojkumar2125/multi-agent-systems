"""Poster: uploads to the right YouTube channel. One saved login per channel."""
from pathlib import Path

SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
          "https://www.googleapis.com/auth/youtube.readonly"]


def service(channel):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    token = Path(f"secrets/token_{channel}.json")
    if not token.exists():
        raise RuntimeError(f"channel '{channel}' is not connected. Run: python main.py login {channel}")
    creds = Credentials.from_authorized_user_file(token)  # keep the scopes the token was granted
    if not creds.valid:
        creds.refresh(Request())
        token.write_text(creds.to_json())
    return build("youtube", "v3", credentials=creds)


def login(channel):
    from google_auth_oauthlib.flow import InstalledAppFlow
    creds = InstalledAppFlow.from_client_secrets_file(
        "secrets/client_secret.json", SCOPES).run_local_server(port=0)
    Path(f"secrets/token_{channel}.json").write_text(creds.to_json())


def publish_at(clock, tz):
    """Next occurrence of HH:MM in tz, as the UTC timestamp YouTube wants (at least 20 min ahead)."""
    from datetime import datetime, timedelta, timezone
    from zoneinfo import ZoneInfo
    now = datetime.now(ZoneInfo(tz))
    h, m = map(int, clock.split(":"))
    t = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if t < now + timedelta(minutes=20):
        t += timedelta(days=1)
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def upload(channel, path, script, privacy, when=None):
    from googleapiclient.http import MediaFileUpload
    req = service(channel).videos().insert(
        part="snippet,status",
        body={"snippet": {"title": script["title"], "description": script["description"][:4900],
                          "tags": script["tags"][:15]},
              "status": {"privacyStatus": "private" if when else privacy,
                         **({"publishAt": when} if when else {}),
                         "selfDeclaredMadeForKids": False,
                         "containsSyntheticMedia": True}},
        media_body=MediaFileUpload(str(path), chunksize=8 * 1024 * 1024, resumable=True))
    res = None
    while res is None:
        _, res = req.next_chunk(num_retries=5)
    return res["id"]


def check(channel, video_id):
    """Used by the main head: ask YouTube whether the video really exists."""
    items = service(channel).videos().list(part="status", id=video_id).execute()["items"]
    if not items:
        return False, "not found on YouTube"
    st = items[0]["status"]
    ok = st["uploadStatus"] in ("uploaded", "processed")
    return ok, f"{st['uploadStatus']}, {st['privacyStatus']}"
