"""Sector head runs the five steps. Main head verifies every sector and writes the report."""
import csv
import json
import time
import traceback
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from . import editor, poster


_day = None


def set_day(d):
    """Pretend today is d (for testing ahead of time)."""
    global _day
    _day = d


def today():
    return _day or date.today()


def day_dir(demo):
    return Path("output") / ("demo" if demo else "") / str(today())


def topic_for(path, day):
    """Read the calendar file. Line format: date | topic | yes/no | optional comparison."""
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [x.strip() for x in line.split("|")] + ["", "", "", ""]
        if parts[0] == str(day):
            return {"topic": parts[1], "yt": parts[2].lower() == "yes", "extra": parts[3]}
    return None


def planned_label(s):
    item = topic_for(s["topics"], today())
    return item, (item[s.get("topic_field", "topic")] if item else "")


def past_titles(root, key):
    out = []
    for f in root.parent.glob(f"*/{key}/status.json"):
        t = json.loads(f.read_text()).get("title")
        if t:
            out.append(t)
    return out[-30:]


def next_movie(root, key, path):
    used = set()
    for f in root.parent.glob(f"*/{key}/status.json"):
        d = json.loads(f.read_text())
        # a movie whose upload failed is not done, so it is tried again
        if d.get("movie") and (d.get("video_id") or d.get("state") == "rendered"):
            used.add(d["movie"])
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and line not in used:
            return line
    raise RuntimeError(f"every movie in {path} is done. Add more lines to it")


def sector_head(key, s, cfg, agents, demo, upload):
    item, label = None, ""
    if s.get("topics"):
        item, label = planned_label(s)
        if not label:
            print(f"[{key}] nothing planned for {today()}, skipping")
            return
        if s.get("topic_field", "topic") == "topic":
            upload = upload and item["yt"]   # other days are built but not uploaded to YouTube
    folder = day_dir(demo) / key
    folder.mkdir(parents=True, exist_ok=True)
    sf = folder / "status.json"
    st = json.loads(sf.read_text()) if sf.exists() else {}
    if st.get("video_id") or (st.get("state") == "rendered" and not upload):
        print(f"[{key}] already done today, skipping")
        return
    step = "research"
    times, agents_reset = {}, agents.reset()

    @contextmanager
    def timed(name):
        t = time.time()
        try:
            yield
        finally:
            times[name] = round(times.get(name, 0) + time.time() - t, 1)

    try:
        video = folder / "video.mp4"
        if not (st.get("rendered") and video.exists()):
            notes, brief, movie = "", None, None
            if s.get("movies"):
                step = "pick movie"
                movie = next_movie(day_dir(demo), key, s["movies"])
                s = {**s, "brief": f"{s['brief']}\nThe movie: {movie}"}
                print(f"[{key}] movie: {movie}")
            elif label:
                s = {**s, "brief": f"{s['brief']}\nToday's topic: {label}"}
                print(f"[{key}] topic: {label}")
            for attempt in range(cfg["max_retries"] + 1):
                step = "research"
                print(f"[{key}] research (try {attempt + 1})")
                with timed("research"):
                    brief = agents.research(s, past_titles(day_dir(demo), key), notes, brief)
                step = "review"
                print(f"[{key}] review")
                with timed("review"):
                    ok, why = agents.review(s, brief) if s.get("review", True) else (True, "")
                if ok:
                    break
                notes = f"The reviewer sent your last brief back: {why}"
            else:
                raise RuntimeError(f"reviewer rejected {attempt + 1} times. Last: {why}")
            (folder / "research.md").write_text(brief)
            step, notes = "script", ""
            print(f"[{key}] script")
            for attempt in range(cfg["max_retries"] + 1):
                try:
                    with timed("script"):
                        script = agents.script(s, brief, notes)
                    if movie:   # guess-the-movie sectors must never give the name away
                        name = movie.split(" (")[0].strip().lower()
                        if name and name in json.dumps(script, ensure_ascii=False).lower():
                            raise ValueError(f"the script contains the movie name '{name}'. Remove it everywhere "
                                             "(title, description, tags, headings, narration) and do not name characters.")
                    break
                except ValueError as e:
                    if attempt == cfg["max_retries"]:
                        raise
                    notes = f"Your last answer was invalid: {e}"
            if not demo and editor.has_stock():
                script["description"] = (script["description"] + "\n\nStock footage: Pexels and Pixabay.")[:4900]
            (folder / "script.json").write_text(json.dumps(script, indent=2, ensure_ascii=False))
            step = "edit"
            print(f"[{key}] edit")
            with timed("edit"):
                editor.build(script, s, folder, demo)
            st = {"rendered": True, "title": script["title"], "state": "rendered", "movie": movie,
                  "topic": label or None,
                  "render_only": bool(item and not item["yt"] and s.get("topic_field", "topic") == "topic")}
            sf.write_text(json.dumps(st))
        if upload:
            step = "post"
            print(f"[{key}] post")
            script = json.loads((folder / "script.json").read_text())
            with timed("post"):
              st["video_id"] = poster.upload(
                s["channel"], video, script, cfg["privacy"],
                poster.publish_at(cfg["publish_time"], cfg["timezone"]) if cfg.get("publish_time") else None)
            st["state"] = "posted"
        st.pop("error", None)
    except Exception as e:
        traceback.print_exc()
        st.update(state="failed", error=f"{step}: {type(e).__name__}: {e}")
    cost = round(agents.cost(cfg["prices"]), 4)
    st["seconds"] = {**st.get("seconds", {}), **times}
    st["cost_usd"] = round(st.get("cost_usd", 0) + cost, 4)   # failed tries cost money too
    sf.write_text(json.dumps(st))
    log = Path("output") / "usage.csv"
    new = not log.exists()
    with log.open("a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["date", "sector", "movie", "state", "research_s", "review_s", "script_s", "edit_s",
                        "post_s", "calls", "input_tokens", "output_tokens", "searches", "usd"])
        u = agents.usage
        w.writerow([today(), key, st.get("movie") or st.get("topic") or "", st["state"]] +
                   [times.get(x, 0) for x in ("research", "review", "script", "edit", "post")] +
                   [u["calls"], u["input"], u["output"], u["searches"], cost])


def extra(st):
    sec = st.get("seconds", {})
    slow = max(sec, key=sec.get) if sec else "-"
    return f" | cost ${st.get('cost_usd', 0):.2f}, {sum(sec.values()):.0f}s total, slowest: {slow}"


def main_head(cfg, demo):
    root = day_dir(demo)
    root.mkdir(parents=True, exist_ok=True)
    lines, posted, planned = [], 0, 0
    for key, s in cfg["sectors"].items():
        sf = root / key / "status.json"
        if not sf.exists() and s.get("topics") and not planned_label(s)[1]:
            continue   # nothing was planned for this sector today
        if not (sf.exists() and json.loads(sf.read_text()).get("render_only")):
            planned += 1
        if not sf.exists():
            lines.append(f"- MISSING  {s['name']}: no report from sector head")
            continue
        st = json.loads(sf.read_text())
        if st.get("video_id"):
            try:
                ok, detail = poster.check(s["channel"], st["video_id"])
            except Exception as e:
                ok, detail = False, f"could not verify: {e}"
            posted += ok
            lines.append(f"- {'POSTED ' if ok else 'PROBLEM'}  {s['name']}: {st['title']} "
                         f"https://youtu.be/{st['video_id']} ({detail}){extra(st)}")
        elif st.get("render_only") and st.get("state") == "rendered":
            lines.append(f"- READY   {s['name']}: {st['title']} (not for YouTube today, video is in {root / key}){extra(st)}")
        elif st.get("state") == "failed":
            lines.append(f"- FAILED   {s['name']}: {st['error']}{extra(st)}")
        else:
            lines.append(f"- NOT POSTED  {s['name']}: {st.get('title')} (video is ready in {root / key}){extra(st)}")
    report = (f"# Main head report, {today()}\n\nVerified on YouTube: {posted} of "
              f"{planned}\n\n" + "\n".join(lines) + "\n")
    (root / "report.md").write_text(report)
    print("\n" + report)
