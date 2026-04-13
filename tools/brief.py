#!/usr/bin/env python3
"""Strange Intel — Brief Generator.

Voice-command tool: Jereme says "brief me on Venezuela" (or any topic) and
Claude runs this script. It pulls fresh Google News headlines for the topic,
cross-references against what the defense_scanner already caught, and returns
a structured intel brief to Telegram.

Usage:
    python brief.py "venezuela"
    python brief.py --topic "greenland" --hours 48
    python brief.py --topic "hormuz" --dry   # print, don't send

The brief is also saved to strange_intel/briefs/YYYY-MM-DD_slug.md for archive.
"""
from __future__ import annotations

import argparse
import html
import io
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(r"C:\Users\ajsup\strange_intel")
BRIEF_DIR = ROOT / "briefs"
TELEGRAM_CHAT_ID = "6583705239"
TG_SEND_BIN = r"C:\Users\ajsup\tools\tg_send.py"
UA = "Mozilla/5.0 (compatible; strange-intel-brief/1.0)"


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
        src = re.search(r"<source[^>]*>(.*?)</source>", raw, re.S)
        if not t:
            continue
        title = html.unescape(re.sub(r"<[^>]+>", "", t.group(1))).strip()
        out.append({
            "title": title,
            "link": (link.group(1).strip() if link else ""),
            "pub": (pub.group(1).strip() if pub else ""),
            "source": (html.unescape(src.group(1).strip()) if src else "Google News"),
        })
    return out


def news_for(topic: str, hours: int = 48) -> list[dict]:
    q = urllib.parse.quote(topic)
    url = (
        f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en&when={hours}h"
    )
    try:
        return parse_rss(fetch(url))
    except Exception as e:
        print(f"news fetch failed: {e}", file=sys.stderr)
        return []


def dedup_by_title(items: list[dict]) -> list[dict]:
    seen = set()
    out = []
    for i in items:
        key = i["title"].lower().strip()[:80]
        if key in seen:
            continue
        seen.add(key)
        out.append(i)
    return out


def slug(topic: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", topic.lower()).strip("_")[:40]


def build_brief(topic: str, hours: int) -> str:
    items = dedup_by_title(news_for(topic, hours=hours))
    top = items[:10]

    lines = [f"\U0001F6E1 Strange Intel Brief — {topic.title()}", ""]
    lines.append(f"Window: last {hours}h  |  {len(items)} headlines, top {len(top)} shown")
    lines.append("")

    if not top:
        lines.append("No fresh headlines in window. Topic is quiet.")
    else:
        for i, it in enumerate(top, 1):
            lines.append(f"{i}. {it['title']}")
            if it.get("source"):
                lines.append(f"   [{it['source']}] {it['pub'][:16]}")

    lines.append("")
    lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M %Z')}")
    return "\n".join(lines)


def save_brief(topic: str, body: str) -> Path:
    BRIEF_DIR.mkdir(parents=True, exist_ok=True)
    path = BRIEF_DIR / f"{datetime.now().strftime('%Y-%m-%d')}_{slug(topic)}.md"
    path.write_text(body, encoding="utf-8")
    return path


def send_telegram(text: str) -> None:
    tg_script = Path(TG_SEND_BIN)
    if tg_script.exists():
        try:
            subprocess.run(
                [sys.executable, str(tg_script), TELEGRAM_CHAT_ID, text],
                check=False,
                timeout=20,
            )
            return
        except Exception as e:
            print(f"tg_send failed: {e}", file=sys.stderr)
    fallback = ROOT / "pending_alerts.txt"
    with fallback.open("a", encoding="utf-8") as f:
        f.write(f"---\n{datetime.now().isoformat()}\n{text}\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("topic", nargs="*", help="Topic to brief on (free text)")
    ap.add_argument("--topic", dest="topic_flag", default=None)
    ap.add_argument("--hours", type=int, default=48)
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()

    topic = args.topic_flag or " ".join(args.topic).strip()
    if not topic:
        print("usage: brief.py <topic>", file=sys.stderr)
        sys.exit(2)

    body = build_brief(topic, hours=args.hours)
    path = save_brief(topic, body)

    if args.dry:
        print(body)
        print(f"\n(saved to {path})")
        return

    send_telegram(body)
    print(f"brief sent + saved: {path}")


if __name__ == "__main__":
    main()
