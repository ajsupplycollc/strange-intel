#!/usr/bin/env python3
"""Strange Intel — Tanker / Shipping OSINT.

AIS workaround for regions aisstream.io doesn't cover (Hormuz, Arabia, Red Sea,
Panama, Venezuela). Instead of live position data, pulls from:

  1. Maritime trade press RSS: gCaptain, Splash247, Marine Insight
  2. Google News queries focused on tanker/dark-fleet/blockade keywords
  3. Topic-biased keyword filtering to surface hits relevant to a theater

Output is a ranked list of shipping intelligence stories — sanction dodges,
dark fleet movements, insurance spikes, port closures, oil flow reports.

Usage:
    python tanker_intel.py                       # global scan
    python tanker_intel.py --topic hormuz
    python tanker_intel.py --topic venezuela --hours 72
    python tanker_intel.py --dry
"""
from __future__ import annotations

import argparse
import hashlib
import html
import io
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

TELEGRAM_CHAT_ID = "6583705239"
TG_SEND_BIN = r"C:\Users\ajsup\tools\tg_send.py"
UA = "Mozilla/5.0 (strange-intel-tanker/1.0)"


@dataclass(frozen=True)
class Source:
    key: str
    label: str
    url: str


# Maritime trade press RSS — all free, no auth.
RSS_SOURCES: tuple[Source, ...] = (
    Source("gcaptain", "gCaptain", "https://gcaptain.com/feed/"),
    Source("splash247", "Splash247", "https://splash247.com/feed/"),
    Source("marineinsight", "Marine Insight", "https://www.marineinsight.com/feed/"),
)

# Google News queries — broader tanker/energy shipping OSINT
GNEWS_QUERIES: tuple[str, ...] = (
    '"dark fleet" OR "shadow fleet" tanker',
    '"Iranian oil" OR "Russian oil" tanker sanctions',
    '"VLCC" OR "Suezmax" Strait Hormuz',
    '"tanker insurance" OR "war risk" shipping',
    '"oil flows" OR "crude exports" sanctions',
)

# Topic → list of filter keywords. Only stories matching any keyword get kept.
TOPIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "hormuz": (
        "hormuz", "persian gulf", "iran", "iranian", "opec", "saudi", "uae",
        "qatar", "kuwait", "fujairah", "blockade", "strait",
    ),
    "venezuela": (
        "venezuela", "pdvsa", "chevron", "maduro", "caracas", "crude",
        "sanctions", "orinoco",
    ),
    "russia": (
        "russia", "russian", "urals", "primorsk", "novorossiysk", "price cap",
        "shadow fleet", "dark fleet",
    ),
    "red sea": (
        "red sea", "bab", "mandeb", "houthi", "yemen", "suez",
    ),
    "panama": (
        "panama", "canal", "hemispheric", "neopanamax",
    ),
    "malacca": (
        "malacca", "singapore", "indonesia", "strait", "china",
    ),
    "china": (
        "china", "chinese", "shandong", "teapot", "dalian", "ningbo",
    ),
}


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
        desc = re.search(
            r"<description>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</description>", raw, re.S
        )
        src = re.search(r"<source[^>]*>(.*?)</source>", raw, re.S)
        if not t:
            continue
        title = html.unescape(re.sub(r"<[^>]+>", "", t.group(1))).strip()
        body = html.unescape(re.sub(r"<[^>]+>", " ", (desc.group(1) if desc else ""))).strip()
        out.append({
            "title": title,
            "body": body,
            "link": (link.group(1).strip() if link else ""),
            "pub": (pub.group(1).strip() if pub else ""),
            "source": (html.unescape(src.group(1).strip()) if src else ""),
        })
    return out


def gnews_query(q: str, hours: int) -> list[dict]:
    url = (
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(q)
        + f"&hl=en-US&gl=US&ceid=US:en&when={hours}h"
    )
    try:
        return parse_rss(fetch(url))
    except Exception as e:
        print(f"gnews query failed ({q}): {e}", file=sys.stderr)
        return []


def collect(topic: str | None, hours: int) -> list[dict]:
    """Gather items from all sources, dedup by title hash, filter by topic."""
    items: list[dict] = []

    for s in RSS_SOURCES:
        try:
            for it in parse_rss(fetch(s.url)):
                it["_feed"] = s.label
                items.append(it)
        except Exception as e:
            print(f"{s.key} fetch failed: {e}", file=sys.stderr)

    for q in GNEWS_QUERIES:
        for it in gnews_query(q, hours):
            it["_feed"] = it.get("source") or "Google News"
            items.append(it)

    # Dedup
    seen: set[str] = set()
    deduped: list[dict] = []
    for it in items:
        h = hashlib.sha1(it["title"].lower().encode("utf-8")).hexdigest()[:16]
        if h in seen:
            continue
        seen.add(h)
        deduped.append(it)

    # Topic keyword filter
    if topic:
        keywords = TOPIC_KEYWORDS.get(topic.lower())
        if not keywords:
            for k, v in TOPIC_KEYWORDS.items():
                if k in topic.lower() or topic.lower() in k:
                    keywords = v
                    break
        if keywords:
            def matches(it: dict) -> bool:
                blob = (it["title"] + " " + it.get("body", "")).lower()
                return any(kw in blob for kw in keywords)
            deduped = [it for it in deduped if matches(it)]

    return deduped


def build_report(topic: str | None, items: list[dict]) -> str:
    label = topic.title() if topic else "Global"
    lines = [f"\u26F4 Strange Intel — Tanker/Shipping OSINT: {label}", ""]
    lines.append(f"Sources: gCaptain + Splash247 + Marine Insight + Google News")
    lines.append("")

    if not items:
        lines.append("No shipping intel matched the filter.")
        lines.append("")
        lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        return "\n".join(lines)

    top = items[:12]
    lines.append(f"{len(items)} items total, top {len(top)}:")
    lines.append("")
    for i, it in enumerate(top, 1):
        lines.append(f"{i}. {it['title']}")
        feed = it.get("_feed", "")
        pub = it.get("pub", "")[:16]
        meta = " | ".join(x for x in [feed, pub] if x)
        if meta:
            lines.append(f"   [{meta}]")

    lines.append("")
    lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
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
    ap.add_argument("--topic", help=f"Bias filter: {list(TOPIC_KEYWORDS)}")
    ap.add_argument("--hours", type=int, default=48, help="Google News window")
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()

    items = collect(args.topic, args.hours)
    body = build_report(args.topic, items)

    if args.dry:
        sys.stdout.write(body + "\n")
    else:
        send_telegram(body)
        sys.stdout.write(f"tanker intel sent: {len(items)} items\n")


if __name__ == "__main__":
    main()
