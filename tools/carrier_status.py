#!/usr/bin/env python3
"""Strange Intel — US Carrier Strike Group Status.

No free AIS API covers military ships (gray hulls dark their transponders).
Instead, this tool builds a status picture by:

  1. Fetching the latest USNI News Fleet Tracker headline/date (authoritative
     weekly open-source publication) — Cloudflare blocks the article body, but
     the RSS feed is clean.
  2. Running a Google News search per major CVN (carrier) for the last 7 days.
  3. Reporting the most recent headline + source per carrier, which collectively
     triangulate where each one is and what it's doing.

Usage:
    python carrier_status.py
    python carrier_status.py --dry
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
TELEGRAM_CHAT_ID = "6583705239"
TG_SEND_BIN = r"C:\Users\ajsup\tools\tg_send.py"
UA = "Mozilla/5.0 (strange-intel-carriers/1.0)"


# Active US Navy nuclear-powered carriers (CVNs). Nimitz retired 2025 but
# Ford-class is coming online. Keep this list in sync with current fleet.
CARRIERS: tuple[tuple[str, str], ...] = (
    ("USS Gerald R. Ford", "CVN-78"),
    ("USS Dwight D. Eisenhower", "CVN-69"),
    ("USS Harry S. Truman", "CVN-75"),
    ("USS Theodore Roosevelt", "CVN-71"),
    ("USS Ronald Reagan", "CVN-76"),
    ("USS George Washington", "CVN-73"),
    ("USS Abraham Lincoln", "CVN-72"),
    ("USS Carl Vinson", "CVN-70"),
    ("USS John C. Stennis", "CVN-74"),
    ("USS George H.W. Bush", "CVN-77"),
    ("USS John F. Kennedy", "CVN-79"),
)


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


def latest_usni_tracker() -> dict | None:
    try:
        xml = fetch("https://news.usni.org/category/fleet-tracker/feed")
    except Exception as e:
        print(f"usni fetch failed: {e}", file=sys.stderr)
        return None
    items = parse_rss(xml)
    # First item is the category page itself sometimes — find one whose title
    # contains "Fleet and Marine Tracker"
    for it in items:
        if "Fleet and Marine Tracker" in it["title"]:
            return it
    return items[0] if items else None


def carrier_news(carrier_name: str) -> dict | None:
    q = urllib.parse.quote(f'"{carrier_name}"')
    url = f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en&when=168h"
    try:
        items = parse_rss(fetch(url))
    except Exception:
        return None
    return items[0] if items else None


def build_status() -> str:
    lines = ["\U0001F6E1 Strange Intel — US Carrier Strike Group Status", ""]

    # USNI tracker headline
    usni = latest_usni_tracker()
    if usni:
        lines.append("\U0001F4DC USNI Fleet Tracker (authoritative weekly):")
        lines.append(f"  {usni['title']}")
        lines.append(f"  {usni['link']}")
    else:
        lines.append("USNI Fleet Tracker: fetch failed")
    lines.append("")
    lines.append("\U0001F6A2 Per-Carrier News (last 7 days):")
    lines.append("")

    for name, hull in CARRIERS:
        hit = carrier_news(name)
        if hit:
            lines.append(f"• {name} ({hull})")
            lines.append(f"  {hit['title']}")
            lines.append(f"  [{hit['source']}] {hit['pub'][:16]}")
        else:
            lines.append(f"• {name} ({hull}) — no recent news (may be in port/maintenance)")
        lines.append("")

    lines.append("Note: No free AIS covers military vessels. This is a news-based")
    lines.append("triangulation, not a live position feed. For live position, need")
    lines.append("paid API (MarineTraffic) or OSINT Twitter accounts.")
    lines.append("")
    lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M %Z')}")
    return "\n".join(lines)


def send_telegram(text: str) -> None:
    tg_script = Path(TG_SEND_BIN)
    if tg_script.exists():
        subprocess.run(
            [sys.executable, str(tg_script), TELEGRAM_CHAT_ID, text],
            check=False,
            timeout=25,
        )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()
    body = build_status()
    if args.dry:
        print(body)
    else:
        send_telegram(body)
        print("carrier status sent")


if __name__ == "__main__":
    main()
