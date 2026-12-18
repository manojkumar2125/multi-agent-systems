"""Researcher, reviewer and scripter. Each is one Claude call with its own instructions."""
import json
import re
from datetime import date


class Agents:
    def __init__(self, model, demo=False, provider="claude", reviewer_model=None, max_searches=3,
                 researcher_model=None):
        self.model, self.demo, self.provider = model, demo, provider
        # a cheaper model for the fact checker (Claude only; Muse keeps one model)
        self.reviewer_model = reviewer_model if provider == "claude" and reviewer_model else model
        self.researcher_model = researcher_model if provider == "claude" and researcher_model else model
        self.search = [{"type": "web_search_20250305", "name": "web_search", "max_uses": max_searches}]
        self.reset()
        if demo:
            return
        if provider == "muse":
            import os
            from openai import OpenAI
            self.client = OpenAI(base_url=os.environ.get("MODEL_API_BASE", "https://api.meta.ai/v1"),
                                 api_key=os.environ["MODEL_API_KEY"], max_retries=4)
        else:
            import anthropic
            self.client = anthropic.Anthropic(max_retries=4)

    def reset(self):
        self.usage = {"input": 0, "output": 0, "searches": 0, "calls": 0}

    def cost(self, prices):
        u = self.usage
        return (u["input"] * prices["input_per_mtok"] + u["output"] * prices["output_per_mtok"]) / 1e6 \
            + u["searches"] * prices["search_per_1000"] / 1000

    def _count(self, usage):
        if usage is None:
            return
        self.usage["calls"] += 1
        self.usage["input"] += (getattr(usage, "input_tokens", 0) or 0) + (getattr(usage, "cache_creation_input_tokens", 0) or 0)
        self.usage["output"] += getattr(usage, "output_tokens", 0) or 0
        stu = getattr(usage, "server_tool_use", None)
        self.usage["searches"] += getattr(stu, "web_search_requests", 0) or 0

    def _ask(self, system, prompt, search=False, model=None):
        model = model or self.model
        if self.provider == "muse":
            r = self.client.responses.create(
                model=model, instructions=system, input=prompt,
                **({"tools": [{"type": "web_search"}]} if search else {}))
            self._count(getattr(r, "usage", None))
            if not r.output_text.strip():
                raise RuntimeError("Muse returned no text")
            return r.output_text
        messages = [{"role": "user", "content": prompt}]
        text = []
        for _ in range(6):
            kw = {"tools": self.search} if search else {}
            with self.client.messages.stream(model=model, max_tokens=16000,
                                             system=system, messages=messages, **kw) as s:
                r = s.get_final_message()
            self._count(r.usage)
            text += [b.text for b in r.content if b.type == "text"]
            if r.stop_reason == "pause_turn":
                messages.append({"role": "assistant", "content": r.content})
                continue
            if r.stop_reason != "end_turn":
                raise RuntimeError(f"model stopped early: {r.stop_reason}")
            return "".join(text)
        raise RuntimeError("model did not finish")

    def research(self, s, past, notes="", previous=None):
        if self.demo:
            return f"Demo brief for {s['name']}. Fact: this is a test. Source: https://example.com"
        rules = ("Rules (a fact checker will reject the brief if you break them):\n"
                 "- Include only what the task asks for. No reception, ratings, box office, remakes "
                 "or trivia unless the task asks.\n"
                 "- Every fact needs a source URL. Leave out anything you cannot source.\n"
                 "- Never include spoilers beyond what the task allows, and do not cite spoiler-heavy reviews.\n"
                 "- If sources disagree (names, ages, dates), say so and use the most reliable one.\n")
        if previous:
            return self._ask(
                f"You are the researcher for the {s['name']} video sector. Today is {date.today()}.",
                f"Task: {s['brief']}\n{rules}\nThe fact checker sent back your brief. Revise it: fix "
                f"every point they raised, keep everything else, and return the full revised brief.\n"
                f"{notes}\n\nYOUR PREVIOUS BRIEF:\n{previous}", search=True, model=self.researcher_model)
        return self._ask(
            f"You are the researcher for the {s['name']} video sector. Today is {date.today()}.",
            f"Task: {s['brief']}\n{rules}\nSearch the web. Write a short research brief with key facts "
            f"and a source URL for every fact. Do not repeat these past videos: {past or 'none'}\n{notes}",
            search=True, model=self.researcher_model)

    def review(self, s, brief):
        if self.demo:
            return True, ""
        out = self._ask(
            f"You are the fact checker for the {s['name']} sector. Today is {date.today()}.",
            f"The assignment was: {s['brief']}\n"
            "Verify this brief with web search. Reject only for problems that would put something wrong "
            "into the video: false or unsourced claims, spoilers beyond the assignment, or content that is "
            "mostly off-assignment. Do not reject for a small amount of accurate extra context or for a "
            "source conflict the brief already flags. "
            "End your reply with exactly one line: APPROVED or REJECTED: <what to fix>\n\n" + brief,
            search=True, model=self.reviewer_model)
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
            'Return only JSON: {"title": str (under 90 chars), "description": str (include source links unless the style rules say otherwise), '
            '"tags": [str], "scenes": [{"heading": str (under 60 chars), "narration": str, '
            '"visual": str (2-4 plain words to search stock footage for this scene, e.g. "cricket stadium crowd")}]}\n'
            "Start a new scene about every 2-3 sentences so the picture changes often.\n"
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
