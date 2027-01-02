#!/usr/bin/env python3
"""
  python main.py demo                 test everything locally, no keys, no uploads
  python main.py run                  make today's videos, do NOT upload
  python main.py run --upload         make and upload (private by default)
  python main.py run --sector cricket  run one sector, even if it is switched off
  python main.py report               main head checks all sectors
  python main.py demo --date 2027-01-04  test a future day from the finance calendar
  python main.py login main           connect your YouTube channel
"""
import argparse
import json
import os
import sys
from pathlib import Path

import yaml

from company import heads, poster
from company.agents import Agents

os.chdir(Path(__file__).resolve().parent)
cfg = yaml.safe_load(Path("config.yaml").read_text())
p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("command", choices=["demo", "run", "report", "login"])
p.add_argument("channel", nargs="?", choices=sorted({s["channel"] for s in cfg["sectors"].values()}))
p.add_argument("--sector", choices=list(cfg["sectors"]))
p.add_argument("--upload", action="store_true")
p.add_argument("--date", help="pretend today is this date, e.g. 2027-01-04")
a = p.parse_args()
if a.date:
    from datetime import date as _d
    heads.set_day(_d.fromisoformat(a.date))

if a.command == "login":
    if not a.channel:
        p.error("say which channel, e.g. python main.py login news")
    poster.login(a.channel)
    sys.exit(f"channel '{a.channel}' connected")

demo = a.command == "demo"
for _s in cfg["sectors"].values():
    _s.setdefault("voice_rate", cfg.get("voice_rate"))
every = cfg["sectors"]
ran_today = lambda k: (heads.day_dir(demo) / k / "status.json").exists()
cfg["sectors"] = {k: s for k, s in every.items() if s.get("enabled", True) or k == a.sector}
if a.command != "report":
    need = "MODEL_API_KEY" if cfg["provider"] == "muse" else "ANTHROPIC_API_KEY"
    key_file = Path(f"secrets/{need.lower()}.txt")
    if not os.environ.get(need) and key_file.exists():
        os.environ[need] = key_file.read_text().strip()
    if not demo and not os.environ.get(need):
        sys.exit(f"Set {need} or put it in {key_file} (see README.md)")
    if not demo:
        from company import editor
        if not editor.has_stock():
            print("::warning title=No footage key::PIXABAY_API_KEY / PEXELS_API_KEY not set, so videos will have "
                  "plain color backgrounds with captions only. Add the secret in Settings > Secrets and variables > Actions.")
        try:
            editor.check_voice(next(iter(cfg["sectors"].values()))["voice"])
        except Exception as e:
            sys.exit(f"Voiceover is not working, so nothing was started (no API money spent): {e}")
    agents = Agents(cfg["model"], demo, cfg["provider"], cfg.get("reviewer_model"),
                    cfg.get("max_searches", 3), cfg.get("researcher_model"))
    for key, s in cfg["sectors"].items():
        if a.sector in (None, key):
            budget = cfg.get("daily_budget_usd")
            spent = sum(json.loads(f.read_text()).get("cost_usd", 0)
                        for f in heads.day_dir(demo).glob("*/status.json"))
            if budget and not demo and not a.sector and spent >= budget:   # a sector you pick by hand skips the daily cap
                print(f"[{key}] stopped: today's spend ${spent:.2f} reached daily_budget_usd ${budget}")
                continue
            heads.sector_head(key, s, cfg, agents, demo, a.upload and not demo)
cfg["sectors"] = {k: s for k, s in every.items() if k in cfg["sectors"] or ran_today(k)}
heads.main_head(cfg, demo)
