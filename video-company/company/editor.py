"""Editor: script -> voiceover + title cards with captions -> MP4."""
import asyncio
import shutil
import subprocess
import textwrap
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


def voice(text, voice_name, out, demo):
    if demo:
        run("ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "2", str(out))
        return
    import time
    import edge_tts
    last = None
    for attempt in range(4):   # Microsoft's free service often drops connections from cloud servers
        try:
            asyncio.run(edge_tts.Communicate(text, voice_name).save(str(out)))
            return
        except Exception as e:
            last = e
            time.sleep(2 * (attempt + 1))
    try:                        # fallback: Google voice (also free, different network path)
        from gtts import gTTS
        lang = voice_name.split("-")[0]
        tld = {"en-IN": "co.in", "en-GB": "co.uk", "en-AU": "com.au"}.get(voice_name[:5], "com")
        gTTS(text, lang=lang, tld=tld).save(str(out))
    except Exception as e:
        raise RuntimeError(f"voiceover failed with edge-tts ({last}) and gTTS ({e})") from e


def check_voice(voice_name="en-US-GuyNeural"):
    """Free test before any paid API call: if no voice works, stop now instead of wasting money."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        voice("Voice check.", voice_name, Path(d) / "check.mp3", False)


def card(heading, caption, size, color, out):
    w, h = size
    img = Image.new("RGB", size, color)
    d = ImageDraw.Draw(img)
    short = h > w
    d.multiline_text((w / 2, h * .32), textwrap.fill(heading, 18 if short else 32),
                     font=font(82), fill="white", anchor="mm", align="center", spacing=18)
    d.multiline_text((w / 2, h * .72), textwrap.fill(caption, 30 if short else 64),
                     font=font(44), fill=(255, 210, 90), anchor="mm", align="center", spacing=14)
    img.save(out)


def chunks(text, n=22):
    words = text.split()
    return [" ".join(words[i:i + n]) for i in range(0, len(words), n)]


def duration(path):
    out = subprocess.check_output([tool("ffprobe"), "-v", "error", "-show_entries", "format=duration",
                                   "-of", "csv=p=0", str(path)])
    return float(out)


def build(script, sector, folder, demo=False):
    size = SIZES[sector["format"]]
    parts = []
    for i, scene in enumerate(script["scenes"]):
        audio = folder / f"s{i}.mp3"
        voice(scene["narration"], sector["voice"], audio, demo)
        total, caps = duration(audio), chunks(scene["narration"])
        nwords = sum(len(c.split()) for c in caps)
        listing = []
        for j, c in enumerate(caps):
            png = folder / f"s{i}_{j}.png"
            card(scene["heading"], c, size, COLORS[i % len(COLORS)], png)
            listing += [f"file '{png.name}'", f"duration {total * len(c.split()) / nwords:.3f}"]
        listing.append(f"file '{png.name}'")
        lst = folder / f"s{i}.txt"
        lst.write_text("\n".join(listing))
        part = folder / f"part{i}.mp4"
        run("ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(audio),
            "-vf", "fps=24,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast",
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
