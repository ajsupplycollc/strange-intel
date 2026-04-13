#!/usr/bin/env python3
"""Strange Intel — Full Picture Brief.

Cross-tool intel: given a topic (e.g. "venezuela", "hormuz"), runs:
  1. News brief (brief.py logic inlined)
  2. Military aircraft lookup over known coordinates for that topic
  3. Combines into one Telegram message with thesis context

This is the product crystallization — one voice note like "full picture on
venezuela" triggers both news and airspace tools in parallel.

Usage:
    python full_picture.py venezuela
    python full_picture.py hormuz --hours 24
    python full_picture.py --topic "taiwan strait" --dry
"""
from __future__ import annotations

import argparse
import html
import io
import math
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

def _lazy_import_siblings():
    """Import sibling tools on demand. Avoids module-level side effects from
    their own sys.stdout rewrapping which can crash interpreter shutdown."""
    sys.path.insert(0, str(Path(__file__).parent))
    try:
        import tanker_intel as tanker  # type: ignore
    except Exception:
        tanker = None
    try:
        import ship_lookup as ships  # type: ignore
    except Exception:
        ships = None
    return tanker, ships

ROOT = Path(r"C:\Users\ajsup\strange_intel")
TELEGRAM_CHAT_ID = "6583705239"
TG_SEND_BIN = r"C:\Users\ajsup\tools\tg_send.py"
UA = "Mozilla/5.0 (strange-intel-fullpicture/1.0)"

# Topic → (lat, lon, search_radius_km, label, thesis)
# These are chokepoints/capitals/theaters — where to look for military air.
TOPIC_COORDS: dict[str, tuple[float, float, int, str, str]] = {
    "venezuela": (10.48, -66.90, 400, "Caracas / Venezuelan airspace",
                  "Trump 'similar to that, higher level.' Chevron still importing crude. Watch for max-pressure escalation."),
    "hormuz": (26.50, 56.30, 300, "Strait of Hormuz",
               "Trump announced full US Navy blockade 2026-04-12. Active war zone."),
    "iran": (32.00, 53.00, 500, "Iran airspace",
             "Active theater. US-Israel strikes ongoing. Watch for B-2/B-52 sorties via Diego Garcia."),
    "taiwan": (23.70, 121.00, 400, "Taiwan Strait",
               "INDOPACOM pivot theater. PLA crossings = early warning. 7th Fleet responses matter."),
    "taiwan strait": (23.70, 121.00, 400, "Taiwan Strait",
                      "INDOPACOM pivot theater. PLA crossings = early warning. 7th Fleet responses matter."),
    "greenland": (72.50, -42.00, 500, "Greenland airspace",
                  "Pentagon negotiating 3 bases with Denmark. Pituffik/Thule. Hegseth doctrine anchor."),
    "panama": (9.00, -79.50, 300, "Panama Canal",
               "Hemispheric doctrine chokepoint. Watch for increased US military presence."),
    "cuba": (22.00, -79.00, 400, "Cuban airspace",
             "Traditional SAM/RC-135 patrol zone. Unusual movements = signal."),
    "ukraine": (49.00, 32.00, 500, "Ukraine airspace",
                "Secondary theater. NATO article 5 exposure. Watch for Baltic/Suwalki incidents."),
    "gaza": (31.50, 34.50, 150, "Gaza / Israel airspace",
             "Connected to Iran theater via Israel. Watch for IDF coordination with US assets."),
    "south china sea": (15.00, 115.00, 600, "South China Sea",
                        "PLAN exercises + US FONOPs. Scarborough Shoal hotspot."),
    "north korea": (39.00, 127.00, 400, "Korean Peninsula",
                    "INDOPACOM northern flank. Watch for B-1B bomber sorties from Guam."),
    "russia": (55.75, 37.62, 600, "Moscow region",
               "Strategic aircraft movements from Engels/Olenya = bomber signal."),
    "diego garcia": (-7.30, 72.41, 500, "Diego Garcia (Indian Ocean)",
                     "US bomber staging for Iran strikes. B-2/B-52 arrivals = escalation tell."),
}


def fetch(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def fetch_json(url: str, timeout: int = 20) -> dict:
    import json
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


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


def news_for(topic: str, hours: int) -> list[dict]:
    q = urllib.parse.quote(topic)
    url = f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en&when={hours}h"
    try:
        items = parse_rss(fetch(url))
    except Exception as e:
        print(f"news fetch failed: {e}", file=sys.stderr)
        return []
    seen = set()
    out = []
    for i in items:
        k = i["title"].lower().strip()[:80]
        if k in seen:
            continue
        seen.add(k)
        out.append(i)
    return out


MIL_PREFIXES = (
    "RCH", "REACH", "GRIM", "BLUE", "DOOM", "SPAR", "NAVY", "CNV", "VV",
    "VM", "MC", "PAT", "SAM", "HERKY", "TREK", "JACK",
)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def aircraft_near(lat: float, lon: float, radius_km: float, mil_only: bool = True) -> list[dict]:
    dlat = radius_km / 111.0
    dlon = radius_km / (111.0 * max(0.1, math.cos(math.radians(lat))))
    url = (
        f"https://opensky-network.org/api/states/all?"
        f"lamin={lat - dlat}&lomin={lon - dlon}&lamax={lat + dlat}&lomax={lon + dlon}"
    )
    try:
        data = fetch_json(url)
    except Exception as e:
        print(f"opensky fetch failed: {e}", file=sys.stderr)
        return []
    states = data.get("states") or []
    hits = []
    for s in states:
        callsign = (s[1] or "").strip().upper()
        if mil_only and not any(callsign.startswith(p) for p in MIL_PREFIXES):
            continue
        if s[5] is None or s[6] is None:
            continue
        dist = haversine_km(lat, lon, s[6], s[5])
        if dist > radius_km:
            continue
        hits.append({
            "callsign": callsign or s[0],
            "country": (s[2] or "").strip(),
            "lat": s[6],
            "lon": s[5],
            "alt_ft": int(s[7] * 3.28084) if s[7] else None,
            "speed_kts": int(s[9] * 1.94384) if s[9] else None,
            "on_ground": bool(s[8]),
            "dist_km": int(dist),
        })
    return hits


def build_full_picture(topic: str, hours: int) -> str:
    _tanker, _ships = _lazy_import_siblings()
    tkey = topic.lower().strip()
    coords = TOPIC_COORDS.get(tkey)
    if not coords:
        # Try loose match
        for k, v in TOPIC_COORDS.items():
            if k in tkey or tkey in k:
                coords = v
                break

    lines = [f"\U0001F6E1 Strange Intel — Full Picture: {topic.title()}", ""]
    lines.append(f"Window: news {hours}h  |  airspace + shipping: live")
    lines.append("")

    # --- News ---
    items = news_for(topic, hours=hours)
    lines.append(f"\U0001F4F0 NEWS ({len(items)} headlines, top 8):")
    lines.append("")
    if not items:
        lines.append("  No fresh headlines.")
    else:
        for i, it in enumerate(items[:8], 1):
            lines.append(f"{i}. {it['title']}")
            lines.append(f"   [{it['source']}] {it['pub'][:16]}")
            if it.get("link"):
                lines.append(f"   {it['link']}")
    lines.append("")

    # --- Airspace ---
    if coords:
        lat, lon, radius, label, thesis = coords
        lines.append(f"\U00002708 AIRSPACE — {label}")
        lines.append(f"  ({lat:.2f}, {lon:.2f}, {radius}km radius, military callsigns only)")
        lines.append("")
        mil = aircraft_near(lat, lon, radius, mil_only=True)
        if not mil:
            lines.append("  No military callsigns detected in radius right now.")
        else:
            lines.append(f"  {len(mil)} military aircraft detected:")
            for ac in mil[:8]:
                alt = f"{ac['alt_ft']:,}ft" if ac['alt_ft'] else "n/a"
                spd = f"{ac['speed_kts']}kts" if ac['speed_kts'] else ""
                ground = " [ON GROUND]" if ac['on_ground'] else ""
                lines.append(f"  • {ac['callsign']} ({ac['country']}) — {alt} {spd} @ {ac['dist_km']}km{ground}")
        lines.append("")
        lines.append(f"Context: {thesis}")
    else:
        lines.append("\U00002708 AIRSPACE: no known coordinate mapping for this topic.")
        lines.append("  (Add one to TOPIC_COORDS in full_picture.py if this topic matters long-term.)")
    lines.append("")

    # --- Tanker / shipping OSINT (works for any topic) ---
    if _tanker is not None:
        lines.append("\u26F4 TANKER / SHIPPING OSINT:")
        lines.append("")
        try:
            items = _tanker.collect(tkey, hours=max(hours, 48))
        except Exception as e:
            items = []
            lines.append(f"  tanker intel failed: {e}")
        if not items:
            lines.append("  No shipping intel matched this topic in the window.")
        else:
            for i, it in enumerate(items[:6], 1):
                lines.append(f"  {i}. {it['title']}")
                feed = it.get("_feed", "") or it.get("source", "")
                pub = it.get("pub", "")[:16]
                meta = " | ".join(x for x in [feed, pub] if x)
                if meta:
                    lines.append(f"     [{meta}]")
                link = it.get("link") or it.get("url")
                if link:
                    lines.append(f"     {link}")
        lines.append("")

    # --- AIS live ship positions (only if topic has bbox + coverage) ---
    if _ships is not None:
        bbox_hit = _ships.TOPIC_BBOXES.get(tkey)
        if not bbox_hit:
            for k, v in _ships.TOPIC_BBOXES.items():
                if k in tkey or tkey in k:
                    bbox_hit = v
                    break
        if bbox_hit:
            import asyncio
            api_key = _ships.load_api_key()
            lat_min, lon_min, lat_max, lon_max, ais_label, _ = bbox_hit
            lines.append(f"\U0001F6A2 LIVE AIS — {ais_label}")
            lines.append("")
            if not api_key:
                lines.append("  (aisstream key missing — skipping live AIS)")
            else:
                try:
                    ships = asyncio.run(_ships.collect_ships(
                        api_key, (lat_min, lon_min, lat_max, lon_max), seconds=15,
                    ))
                except Exception as e:
                    ships = {}
                    lines.append(f"  AIS query failed: {e}")
                if not ships:
                    lines.append("  No AIS contacts (region may be outside aisstream coverage).")
                else:
                    tankers = [s for s in ships.values() if s.is_tanker()]
                    lines.append(
                        f"  {len(ships)} contacts, {len(tankers)} tankers "
                        f"(top 5):"
                    )
                    for s in list(ships.values())[:5]:
                        name = s.name or f"MMSI {s.mmsi}"
                        pos = (
                            f"{s.lat:.2f},{s.lon:.2f}" if s.lat is not None else "no pos"
                        )
                        sog = f"{s.sog_knots:.1f}kn" if s.sog_knots is not None else ""
                        lines.append(f"  • {name} [{s.type_label()}] {pos} {sog}")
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
    ap.add_argument("topic", nargs="*")
    ap.add_argument("--topic", dest="topic_flag", default=None)
    ap.add_argument("--hours", type=int, default=48)
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()
    topic = args.topic_flag or " ".join(args.topic).strip()
    if not topic:
        print("usage: full_picture.py <topic>", file=sys.stderr)
        sys.exit(2)
    body = build_full_picture(topic, hours=args.hours)
    if args.dry:
        print(body)
        return
    send_telegram(body)
    print(f"sent full picture: {topic}")


if __name__ == "__main__":
    main()
