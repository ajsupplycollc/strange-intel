#!/usr/bin/env python3
"""Strange Intel — Defense News Scanner (Phase 1).

Polls tier-1 defense outlets (TWZ, Defense One, Naval News, Breaking Defense via
Google News fallback), filters by topical keywords per category, dedups by
headline hash, and pings Jereme via Telegram on new hits.

Phase 1 scope: news feed only. No tools, no voice commands, no real-time
aircraft/ship tracking — those come in Phase 2.

Runs every 30 min via schtasks. Separate state from the crypto scanner so the
two don't clobber each other.
"""
from __future__ import annotations

import hashlib
import html
import io
import json
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

ROOT = Path(r"C:\Users\ajsup\strange_intel")
STATE_FILE = ROOT / "state.json"
LOG_FILE = ROOT / "defense.log"

TELEGRAM_CHAT_ID = "6583705239"
TG_SEND_BIN = r"C:\Users\ajsup\tools\tg_send.py"

UA = "Mozilla/5.0 (compatible; strange-intel-scanner/1.0)"


# ---------------------------------------------------------------------------
# Sources — direct RSS where possible, Google News fallback for bot-blocked.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Source:
    id: str
    name: str
    url: str
    kind: str  # "rss" (direct) or "gnews" (google news wrapper)


SOURCES: tuple[Source, ...] = (
    Source("twz", "The War Zone", "https://www.twz.com/feed", "rss"),
    Source("defenseone", "Defense One", "https://www.defenseone.com/rss/all/", "rss"),
    Source("navalnews", "Naval News", "https://www.navalnews.com/feed/", "rss"),
    # Breaking Defense blocks direct RSS (403), use Google News as proxy.
    Source(
        "breakingdefense",
        "Breaking Defense",
        "https://news.google.com/rss/search?q=site:breakingdefense.com&hl=en-US&gl=US&ceid=US:en",
        "gnews",
    ),
    Source(
        "c4isrnet",
        "C4ISRNET",
        "https://news.google.com/rss/search?q=site:c4isrnet.com&hl=en-US&gl=US&ceid=US:en",
        "gnews",
    ),
)


# ---------------------------------------------------------------------------
# Categories — headlines match AT LEAST ONE keyword to fire in a category.
# A single headline can hit multiple categories; the alert is grouped by category.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Category:
    id: str
    label: str
    keywords: tuple[str, ...]
    thesis: str


CATEGORIES: tuple[Category, ...] = (
    Category(
        id="us_operations",
        label="US Military Operations",
        keywords=(
            "centcom", "indopacom", "africom", "eucom", "southcom", "northcom",
            "101st airborne", "82nd airborne", "carrier strike group", "csg",
            "marine expeditionary", "navy deploy", "air force deploy",
            "b-1", "b-2", "b-21", "b-52", "f-22", "f-35", "raptor",
            "tomahawk", "cruise missile", "airstrike", "sortie",
            "uss ", "css ", "expeditionary", "naval deployment",
        ),
        thesis="Active US force movements. Anything unusual = watch.",
    ),
    Category(
        id="hemispheric",
        label="Greater North America / Hemispheric",
        keywords=(
            "greater north america", "donroe doctrine", "trump corollary",
            "monroe doctrine", "western hemisphere", "hegseth", "hemispheric",
            "greenland", "pituffik", "thule", "panama canal", "panama",
            "venezuela", "maduro", "pdvsa", "chevron", "gulf of america",
            "mexico border", "cartel", "fentanyl cartel",
        ),
        thesis="Hegseth's named doctrine. Watch for Venezuela, Greenland, Panama, Mexico escalation.",
    ),
    Category(
        id="iran_hormuz",
        label="Iran / Hormuz",
        keywords=(
            "iran", "tehran", "irgc", "hormuz", "strait of hormuz",
            "qassem", "khamenei", "ayatollah", "iranian", "houthi",
            "red sea", "bab el-mandeb", "diego garcia", "raf fairford",
            "iran strike", "iran nuclear", "fordow", "natanz",
        ),
        thesis="Active theater. Blockade announced 2026-04-12. Watch for escalation/de-escalation.",
    ),
    Category(
        id="china_taiwan",
        label="China / Taiwan / INDOPACOM",
        keywords=(
            "taiwan", "taipei", "pla ", "plaaf", "plan ", "prc ",
            "china military", "chinese military", "xi jinping",
            "south china sea", "scarborough", "taiwan strait",
            "indopacom", "pacific fleet", "7th fleet",
            "japan defense", "korea ", "nk ", "pyongyang",
        ),
        thesis="Pacific pivot. INDOPACOM movements + Taiwan Strait crossings are the early tell.",
    ),
    Category(
        id="russia_ukraine",
        label="Russia / Ukraine / EUCOM",
        keywords=(
            "ukraine", "kyiv", "russia", "putin", "moscow", "kremlin",
            "zaporizhzhia", "donetsk", "crimea", "kherson", "bakhmut",
            "storm shadow", "atacms", "himars", "patriot", "f-16 ukraine",
            "nato eastern", "suwalki", "baltic",
        ),
        thesis="Secondary theater but NATO article 5 exposure. Watch for Baltic/Suwalki incidents.",
    ),
    Category(
        id="defense_tech",
        label="Defense Tech / Procurement",
        keywords=(
            "anduril", "palantir", "shield ai", "skydio", "saronic",
            "hypersonic", "dark eagle", "lrhw", "ngad", "b-21 raider",
            "collaborative combat aircraft", "cca", "loyal wingman",
            "replicator", "dod budget", "ndaa", "pentagon contract",
            "drone swarm", "counter-drone", "c-uas",
        ),
        thesis="Where the new money and tech is going. Anduril/Palantir moves = Palmer Luckey pattern.",
    ),
)


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

@dataclass
class State:
    seen_hashes: set[str] = field(default_factory=set)
    last_run: str | None = None

    def to_dict(self) -> dict:
        return {"seen_hashes": sorted(self.seen_hashes), "last_run": self.last_run}

    @classmethod
    def load(cls) -> "State":
        if not STATE_FILE.exists():
            return cls()
        try:
            raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            return cls(seen_hashes=set(raw.get("seen_hashes", [])), last_run=raw.get("last_run"))
        except Exception as e:
            log(f"state load failed: {e}")
            return cls()

    def save(self) -> None:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def log(msg: str) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line)
    try:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def hash_headline(title: str, link: str) -> str:
    return hashlib.sha1(f"{title}|{link}".encode("utf-8", "replace")).hexdigest()[:16]


def fetch(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def parse_rss(xml: str) -> list[dict]:
    items = re.findall(r"<item>(.*?)</item>", xml, re.S)
    out = []
    for raw in items:
        t = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", raw, re.S)
        link = re.search(r"<link>(.*?)</link>", raw, re.S)
        pub = re.search(r"<pubDate>(.*?)</pubDate>", raw, re.S)
        desc = re.search(r"<description>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</description>", raw, re.S)
        if not t:
            continue
        title = html.unescape(re.sub(r"<[^>]+>", "", t.group(1))).strip()
        description = html.unescape(re.sub(r"<[^>]+>", "", desc.group(1))).strip() if desc else ""
        out.append({
            "title": title,
            "link": (link.group(1).strip() if link else ""),
            "pub": (pub.group(1).strip() if pub else ""),
            "description": description[:300],
        })
    return out


def match_categories(title: str, description: str) -> list[Category]:
    """Return all categories whose keywords match this headline."""
    blob = (title + " " + description).lower()
    hits = []
    for cat in CATEGORIES:
        if any(kw in blob for kw in cat.keywords):
            hits.append(cat)
    return hits


DIGEST_QUEUE = Path(r"C:\Users\ajsup\strange_intel\digest_queue.jsonl")


def send_telegram(text: str) -> None:
    """Queue alert for the hourly digest. Real-time sending disabled 2026-04-13
    to stop notification flooding. hourly_digest.py drains this queue."""
    DIGEST_QUEUE.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "ts": datetime.now().isoformat(),
        "source": "defense",
        "text": text,
    }
    with DIGEST_QUEUE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------------------
# Main scan
# ---------------------------------------------------------------------------

def scan(state: State, dry_run: bool = False) -> int:
    """Scan all sources, group fresh hits by category, fire one alert per category."""
    alerts = 0
    # category_id -> list of (source_name, item, categories_hit)
    buckets: dict[str, list[tuple[str, dict]]] = {c.id: [] for c in CATEGORIES}

    for src in SOURCES:
        try:
            xml = fetch(src.url)
        except Exception as e:
            log(f"[{src.id}] fetch failed: {e}")
            continue

        items = parse_rss(xml)
        log(f"[{src.id}] {len(items)} items in feed")

        for item in items:
            cats = match_categories(item["title"], item.get("description", ""))
            if not cats:
                continue
            h = hash_headline(item["title"], item["link"])
            if h in state.seen_hashes:
                continue
            state.seen_hashes.add(h)
            for cat in cats:
                buckets[cat.id].append((src.name, item))

    for cat in CATEGORIES:
        hits = buckets[cat.id]
        if not hits:
            continue
        # Cap at 5 per category per run.
        hits = hits[:5]

        lines = [f"\U0001F6E1 Strange Intel — {cat.label}", ""]
        for source_name, item in hits:
            lines.append(f"• {item['title']}")
            lines.append(f"  [{source_name}] {item['pub'][:16]}")
            if item.get("link"):
                lines.append(f"  {item['link']}")
        lines.append("")
        lines.append(f"Context: {cat.thesis}")

        msg = "\n".join(lines)
        log(f"[{cat.id}] alert: {len(hits)} headlines")
        if dry_run:
            print("--- DRY RUN ALERT ---")
            print(msg)
            print("--- END ---\n")
        else:
            send_telegram(msg)
        alerts += 1
        time.sleep(1)

    state.last_run = datetime.now(timezone.utc).isoformat()
    state.save()
    return alerts


def main() -> None:
    state = State.load()
    dry = "--dry" in sys.argv or "--dry-run" in sys.argv
    bootstrap = "--bootstrap" in sys.argv

    if not state.seen_hashes and not bootstrap:
        log("first run: baselining seen headlines (no alerts will fire)")
        for src in SOURCES:
            try:
                xml = fetch(src.url)
            except Exception:
                continue
            for item in parse_rss(xml):
                if match_categories(item["title"], item.get("description", "")):
                    state.seen_hashes.add(hash_headline(item["title"], item["link"]))
            time.sleep(1)
        state.save()
        log(f"baseline complete: {len(state.seen_hashes)} headlines marked seen")
        return

    n = scan(state, dry_run=dry)
    log(f"scan complete: {n} alerts fired, {len(state.seen_hashes)} seen total")


if __name__ == "__main__":
    main()
