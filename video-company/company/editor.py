"""Editor: script -> voiceover + title cards with captions -> MP4."""
import asyncio
import json
import os
import shutil
import subprocess
import textwrap
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SIZES = {"short": (1080, 1920), "landscape": (1920, 1080)}
COLORS = [(20, 33, 61), (56, 29, 42), (19, 49, 43), (43, 37, 70)]
FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
         "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
         "C:/Windows/Fonts/arialbd.ttf"]


def font(size):
    for f in FONTS:
        if Path(f).exists():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default(size)


def tool(name):
    """Find ffmpeg/ffprobe even if the shell's PATH lacks the Homebrew folder."""
    for path in (shutil.which(name), f"/opt/homebrew/bin/{name}", f"/usr/local/bin/{name}"):
        if path and Path(path).exists():
            return path
    raise RuntimeError(f"{name} not found. Install FFmpeg (Mac: brew install ffmpeg).")


def run(*args):
    subprocess.run([tool(args[0]), *args[1:]], check=True, capture_output=True)


def voice(text, voice_name, out, demo, rate="+0%"):
    if demo:
        run("ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "2", str(out))
        return
    import time
    import edge_tts
    last = None
    for attempt in range(4):   # Microsoft's free service often drops connections from cloud servers
        try:
            asyncio.run(edge_tts.Communicate(text, voice_name, rate=rate, volume="+8%").save(str(out)))
            return
        except Exception as e:
            last = e
            time.sleep(2 * (attempt + 1))
    try:                        # fallback: Google voice (also free, different network path)
        from gtts import gTTS
        lang = voice_name.split("-")[0]
        tld = {"en-IN": "co.in", "en-GB": "co.uk", "en-AU": "com.au"}.get(voice_name[:5], "com")
        gTTS(text, lang=lang, tld=tld).save(str(out))
        speed = 1 + float(rate.strip("%+")) / 100          # gTTS has no speed control: speed it up here
        if abs(speed - 1) > .01:
            slow = Path(out).with_name("slow_" + Path(out).name)
            Path(out).rename(slow)
            run("ffmpeg", "-y", "-i", str(slow), "-filter:a", f"atempo={speed:.2f}", str(out))
            slow.unlink()
    except Exception as e:
        raise RuntimeError(f"voiceover failed with edge-tts ({last}) and gTTS ({e})") from e


def check_voice(voice_name="en-US-GuyNeural"):
    """Free test before any paid API call: if no voice works, stop now instead of wasting money."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        voice("Voice check.", voice_name, Path(d) / "check.mp3", False)


def chunks(text, n=22):
    words = text.split()
    return [" ".join(words[i:i + n]) for i in range(0, len(words), n)]


def duration(path):
    out = subprocess.check_output([tool("ffprobe"), "-v", "error", "-show_entries", "format=duration",
                                   "-of", "csv=p=0", str(path)])
    return float(out)


def _key(name):
    v = os.environ.get(name)
    if v:
        return v.strip()
    f = Path("secrets") / f"{name.lower()}.txt"
    return f.read_text().strip() if f.exists() else None


def has_stock():
    return bool(_key("PEXELS_API_KEY") or _key("PIXABAY_API_KEY"))


def _get(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": "video-company", **(headers or {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def _find(query, size):
    """Stock clips and photos for a search, best first: [{kind, url, id}]. Pexels first, then Pixabay."""
    w, h = size
    tall = h > w
    out = []
    q = urllib.parse.quote(query)
    pk, xk = _key("PEXELS_API_KEY"), _key("PIXABAY_API_KEY")
    try:
        if pk:
            head = {"Authorization": pk}
            orient = "portrait" if tall else "landscape"
            d = json.loads(_get(f"https://api.pexels.com/videos/search?query={q}&per_page=15&orientation={orient}", head))
            for v in d.get("videos", []):
                files = [f for f in v["video_files"] if f.get("file_type") == "video/mp4" and f.get("width")]
                good = sorted((f for f in files if f["width"] >= 720), key=lambda f: f["width"]) or files
                if good:
                    out.append({"kind": "video", "url": good[0]["link"], "id": f"pexels-v{v['id']}"})
            d = json.loads(_get(f"https://api.pexels.com/v1/search?query={q}&per_page=10&orientation={orient}", head))
            for ph in d.get("photos", []):
                out.append({"kind": "image", "url": ph["src"]["large2x"], "id": f"pexels-p{ph['id']}"})
    except Exception as e:
        print(f"  (pexels '{query}' failed: {e})")
    try:
        if xk:
            d = json.loads(_get(f"https://pixabay.com/api/videos/?key={xk}&q={q}&per_page=15"))
            for v in d.get("hits", []):
                for size_name in ("medium", "small", "large"):
                    f = v["videos"].get(size_name)
                    if f and f.get("url") and (f["height"] > f["width"]) == tall:
                        out.append({"kind": "video", "url": f["url"], "id": f"pixabay-v{v['id']}"})
                        break
            orient = "vertical" if tall else "horizontal"
            d = json.loads(_get(f"https://pixabay.com/api/?key={xk}&q={q}&image_type=photo&orientation={orient}&per_page=10"))
            for ph in d.get("hits", []):
                out.append({"kind": "image", "url": ph["largeImageURL"], "id": f"pixabay-p{ph['id']}"})
    except Exception as e:
        print(f"  (pixabay '{query}' failed: {e})")
    out.sort(key=lambda m: m["kind"] != "video")   # moving footage first
    return out


def _download(m, folder):
    ext = ".mp4" if m["kind"] == "video" else ".jpg"
    dest = folder / (m["id"] + ext)
    if not dest.exists():
        dest.write_bytes(_get(m["url"]))
    return dest


def _hex(c):
    return "0x%02x%02x%02x" % c


def _background(media, kind, color, size, dur, out):
    """One background shot (no sound) of the given length: stock clip, slow-zoom photo, or plain color."""
    w, h = size
    enc = ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-an", str(out)]
    if kind == "video":
        run("ffmpeg", "-y", "-stream_loop", "-1", "-i", str(media), "-t", f"{dur:.3f}", "-vf",
            f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps=24", *enc)
    elif kind == "image":
        frames = max(1, int(dur * 24))
        bw, bh = w * 3 // 2 // 2 * 2, h * 3 // 2 // 2 * 2
        run("ffmpeg", "-y", "-i", str(media), "-vf",
            f"scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},"
            f"zoompan=z='min(zoom+0.0007,1.2)':d={frames}:s={w}x{h}:fps=24",
            "-frames:v", str(frames), *enc)
    else:
        run("ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c={_hex(color)}:s={w}x{h}:r=24", "-t", f"{dur:.3f}", *enc)


def caption(text, size, out):
    """Transparent PNG with the caption in big white letters and a dark outline."""
    w, h = size
    tall = h > w
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.multiline_text((w / 2, h * (.70 if tall else .82)), textwrap.fill(text, 20 if tall else 42),
                     font=font(70 if tall else 56), fill="white", stroke_width=7, stroke_fill="black",
                     anchor="mm", align="center", spacing=14)
    img.save(out)


def build(script, sector, folder, demo=False):
    size = SIZES[sector["format"]]
    tall = size[1] > size[0]
    stock = not demo and has_stock()
    used, parts = set(), []
    for i, scene in enumerate(script["scenes"]):
        audio = folder / f"s{i}.mp3"
        voice(scene["narration"], sector["voice"], audio, demo, sector.get("voice_rate") or "+0%")
        total, caps = duration(audio), chunks(scene["narration"], 7)
        # background: several different clips/photos per scene so the picture keeps changing
        shots = []
        if stock:
            want = max(1, min(8, round(total / (4 if tall else 6))))
            query = scene.get("visual") or scene["heading"]
            for m in _find(query, size):
                if m["id"] in used or len(shots) >= want:
                    continue
                try:
                    shots.append((m["kind"], _download(m, folder)))
                    used.add(m["id"])
                except Exception as e:
                    print(f"  (download failed: {e})")
        if not shots:
            if stock:
                print(f"  (no footage found for '{scene.get('visual') or scene['heading']}', using a plain background)")
            shots = [("color", None)]
        bgs = []
        for k, (kind, media) in enumerate(shots):
            bg = folder / f"s{i}_bg{k}.mp4"
            _background(media, kind, COLORS[i % len(COLORS)], size, total / len(shots), bg)
            bgs.append(bg)
        bglist = folder / f"s{i}_bg.txt"
        bglist.write_text("\n".join(f"file '{b.name}'" for b in bgs))
        bgall = folder / f"s{i}_bg.mp4"
        run("ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(bglist), "-c", "copy", str(bgall))
        # captions on top, timed by how many words each one holds
        nwords = sum(len(c.split()) for c in caps)
        inputs, chain, t, last = ["-i", str(bgall), "-i", str(audio)], [], 0.0, "0:v"
        for j, c in enumerate(caps):
            png = folder / f"s{i}_{j}.png"
            caption(c, size, png)
            span = total * len(c.split()) / nwords
            inputs += ["-i", str(png)]
            chain.append(f"[{last}][{j + 2}:v]overlay=0:0:enable='between(t,{t:.3f},{t + span:.3f})'[v{j}]")
            last, t = f"v{j}", t + span
        part = folder / f"part{i}.mp4"
        run("ffmpeg", "-y", *inputs, "-filter_complex", ";".join(chain), "-map", f"[{last}]", "-map", "1:a",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "44100", "-ac", "1", "-t", f"{total:.3f}", str(part))
        parts.append(part)
    allparts = folder / "parts.txt"
    allparts.write_text("\n".join(f"file '{p.name}'" for p in parts))
    out = folder / "video.mp4"
    run("ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(allparts), "-c", "copy",
        "-movflags", "+faststart", str(out))
    if duration(out) < 1:
        raise RuntimeError("rendered video is empty")
    return out
