"""Researcher, reviewer and scripter. Each is one Claude call with its own instructions."""
import json
import re
from datetime import date

SEARCH = [{"type": "web_search_20250305", "name": "web_search", "max_uses": 6}]


class Agents:
    def __init__(self, model, demo=False):
        self.model, self.demo = model, demo
        if not demo:
            import anthropic
            self.client = anthropic.Anthropic(max_retries=4)

    def _ask(self, system, prompt, search=False):
        messages = [{"role": "user", "content": prompt}]
        text = []
        for _ in range(6):
            kw = {"tools": SEARCH} if search else {}
            with self.client.messages.stream(model=self.model, max_tokens=16000,
                                             system=system, messages=messages, **kw) as s:
                r = s.get_final_message()
            text += [b.text for b in r.content if b.type == "text"]
            if r.stop_reason == "pause_turn":
                messages.append({"role": "assistant", "content": r.content})
                continue
            if r.stop_reason != "end_turn":
                raise RuntimeError(f"model stopped early: {r.stop_reason}")
            return "".join(text)
        raise RuntimeError("model did not finish")

    def research(self, s, past, notes=""):
        if self.demo:
            return f"Demo brief for {s['name']}. Fact: this is a test. Source: https://example.com"
        return self._ask(
            f"You are the researcher for the {s['name']} video sector. Today is {date.today()}.",
            f"Task: {s['brief']}\nSearch the web. Write a research brief with key facts and a source URL "
            f"for every fact. Do not repeat these past videos: {past or 'none'}\n{notes}", search=True)

    def review(self, s, brief):
        if self.demo:
            return True, ""
        out = self._ask(
            f"You are the fact checker for the {s['name']} sector. Today is {date.today()}.",
            f"The assignment was: {s['brief']}\n"
            "Verify this brief with web search. Reject anything off-assignment, unsourced or false. "
            "End your reply with exactly one line: APPROVED or REJECTED: <what to fix>\n\n" + brief,
            search=True)
        last = out.strip().splitlines()[-1].strip("* ")
        return last == "APPROVED", last

    def script(self, s, brief, notes=""):
        if self.demo:
            return {"title": f"Demo {s['name']} video", "description": "Demo run",
                    "tags": ["demo"],
                    "scenes": [{"heading": s["name"], "narration": "This is the first demo scene."},
                               {"heading": "It works", "narration": "This is the second demo scene."}]}
        out = self._ask(
            f"You are the scriptwriter for the {s['name']} sector. Simple spoken English.",
            f"Write a video script of about {s['words']} words using ONLY facts from the brief. Strong hook first.\n{s.get('style', '')}\n"
            'Return only JSON: {"title": str (under 90 chars), "description": str (include source links), '
            '"tags": [str], "scenes": [{"heading": str (under 60 chars), "narration": str}]}\n'
            f"{notes}\nBRIEF:\n{brief}")
        return parse_script(out)


def parse_script(out):
    m = re.search(r"\{.*\}", out, re.S)
    if not m:
        raise ValueError("scriptwriter returned no JSON")
    d = json.loads(m.group(0))
    if not d.get("title") or not d.get("scenes"):
        raise ValueError("script is missing a title or scenes")
    for sc in d["scenes"]:
        if not sc.get("heading") or not sc.get("narration"):
            raise ValueError("a scene is missing its heading or narration")
    d["title"] = d["title"][:100]
    d.setdefault("description", "")
    d.setdefault("tags", [])
    return d
