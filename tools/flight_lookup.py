#!/usr/bin/env python3
"""Strange Intel — Flight Lookup (Phase 2b).

OpenSky Network-based flight tracking. Free, no auth for basic queries.
OpenSky rate limit: 10 req / 10s anonymous, plenty for ad-hoc lookups.

Usage:
    python flight_lookup.py --callsign RCH123        # Reach (US military airlift)
    python flight_lookup.py --icao24 ae0001          # ICAO24 hex
    python flight_lookup.py --near 25.8,-80.2 --radius 100  # radius in km
    python flight_lookup.py --military --near 25.8,-80.2 --radius 200
    python flight_lookup.py --carriers               # known US military prefixes

Military callsign prefixes detected:
    RCH/REACH (USAF AMC airlift), GRIM (B-52), NAVY, CNV (Navy),
    DOOM (bombers), SPAR (spec ops), VIVI, TREK, JACK (various).
"""
from __future__ import annotations

import argparse
import io
import json
import math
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

ROOT = Path(r"C:\Users\ajsup\strange_intel")
TELEGRAM_CHAT_ID = "6583705239"
TG_SEND_BIN = r"C:\Users\ajsup\tools\tg_send.py"
UA = "Mozilla/5.0 (strange-intel-flightlookup/1.0)"

OPENSKY_BASE = "https://opensky-network.org/api"

# Known US military callsign prefixes — not exhaustive but covers most common.
MIL_PREFIXES = (
    "RCH", "REACH",   # USAF Air Mobility Command
    "GRIM", "BLUE",   # USAF B-52
    "DOOM",           # bombers
    "SPAR",           # spec ops / VIP
    "NAVY", "CNV", "VV", "VM",  # US Navy
    "MC",             # Marines
    "PAT",            # Army
    "SAM",            # Special Air Mission (VIP/WH)
    "HERKY",          # C-130 training
    "TREK", "JACK",
)


def fetch(url: str, timeout: int = 15) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


@dataclass
class Aircraft:
    icao24: str
    callsign: str
    country: str
    lon: float | None
    lat: float | None
    alt_m: float | None
    on_ground: bool
    velocity_ms: float | None
    heading_deg: float | None
    vertical_rate: float | None
    squawk: str | None

    @classmethod
    def from_state(cls, s: list) -> "Aircraft":
        return cls(
            icao24=(s[0] or "").strip(),
            callsign=(s[1] or "").strip(),
            country=(s[2] or "").strip(),
            lon=s[5],
            lat=s[6],
            alt_m=s[7],
            on_ground=bool(s[8]),
            velocity_ms=s[9],
            heading_deg=s[10],
            vertical_rate=s[11],
            squawk=s[14],
        )

    def is_military(self) -> bool:
        cs = self.callsign.upper()
        return any(cs.startswith(p) for p in MIL_PREFIXES)

    def altitude_ft(self) -> int | None:
        return int(self.alt_m * 3.28084) if self.alt_m else None

    def speed_knots(self) -> int | None:
        return int(self.velocity_ms * 1.94384) if self.velocity_ms else None

    def format(self) -> str:
        parts = [f"{self.callsign or self.icao24} ({self.country})"]
        if self.lat is not None and self.lon is not None:
            parts.append(f"  {self.lat:.4f}, {self.lon:.4f}")
        if self.alt_m is not None:
            alt = self.altitude_ft()
            parts.append(f"  alt {alt:,}ft" if not self.on_ground else "  ON GROUND")
        if self.velocity_ms is not None and not self.on_ground:
            kts = self.speed_knots()
            parts.append(f"  {kts}kts, heading {int(self.heading_deg or 0)}°")
        if self.squawk and self.squawk != "1200":
            parts.append(f"  squawk {self.squawk}")
        if self.is_military():
            parts.append("  ⚠ MILITARY CALLSIGN")
        return "\n".join(parts)


def all_states_bbox(lamin: float, lomin: float, lamax: float, lomax: float) -> list[Aircraft]:
    url = f"{OPENSKY_BASE}/states/all?lamin={lamin}&lomin={lomin}&lamax={lamax}&lomax={lomax}"
    data = fetch(url)
    states = data.get("states") or []
    return [Aircraft.from_state(s) for s in states]


def lookup_callsign(callsign: str) -> list[Aircraft]:
    # OpenSky doesn't expose direct callsign filter on /states/all without auth,
    # so we pull all and filter. This is heavy — ~15k aircraft globally.
    # Prefer bbox search when possible.
    data = fetch(f"{OPENSKY_BASE}/states/all")
    states = data.get("states") or []
    target = callsign.upper().strip()
    hits = []
    for s in states:
        ac = Aircraft.from_state(s)
        if ac.callsign.upper().startswith(target):
            hits.append(ac)
    return hits


def lookup_icao24(icao24: str) -> list[Aircraft]:
    url = f"{OPENSKY_BASE}/states/all?icao24={icao24.lower()}"
    data = fetch(url)
    states = data.get("states") or []
    return [Aircraft.from_state(s) for s in states]


def near(lat: float, lon: float, radius_km: float, mil_only: bool = False) -> list[Aircraft]:
    # Build bbox ~radius_km around point (rough: 1 deg lat ≈ 111km)
    dlat = radius_km / 111.0
    dlon = radius_km / (111.0 * max(0.1, math.cos(math.radians(lat))))
    states = all_states_bbox(lat - dlat, lon - dlon, lat + dlat, lon + dlon)
    hits = []
    for ac in states:
        if ac.lat is None or ac.lon is None:
            continue
        dist = haversine_km(lat, lon, ac.lat, ac.lon)
        if dist > radius_km:
            continue
        if mil_only and not ac.is_military():
            continue
        hits.append(ac)
    return hits


def format_results(title: str, hits: list[Aircraft], limit: int = 15) -> str:
    lines = [f"\U00002708 Strange Intel Flight Lookup — {title}", ""]
    if not hits:
        lines.append("No aircraft found.")
    else:
        lines.append(f"{len(hits)} aircraft, showing top {min(limit, len(hits))}:")
        lines.append("")
        for ac in hits[:limit]:
            lines.append(ac.format())
            lines.append("")
    lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M %Z')}")
    lines.append("Source: OpenSky Network")
    return "\n".join(lines)


def send_telegram(text: str) -> None:
    tg_script = Path(TG_SEND_BIN)
    if tg_script.exists():
        subprocess.run(
            [sys.executable, str(tg_script), TELEGRAM_CHAT_ID, text],
            check=False,
            timeout=20,
        )


def parse_near(s: str) -> tuple[float, float]:
    parts = re.split(r"[,\s]+", s.strip())
    return float(parts[0]), float(parts[1])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--callsign", help="Aircraft callsign prefix (e.g. RCH, AAL123)")
    ap.add_argument("--icao24", help="ICAO24 hex (e.g. ae0001)")
    ap.add_argument("--near", help="lat,lon coords (e.g. 25.8,-80.2)")
    ap.add_argument("--radius", type=float, default=100.0, help="Radius in km for --near")
    ap.add_argument("--military", action="store_true", help="Filter to military callsigns only")
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()

    if args.callsign:
        title = f"Callsign '{args.callsign}'"
        hits = lookup_callsign(args.callsign)
    elif args.icao24:
        title = f"ICAO24 {args.icao24}"
        hits = lookup_icao24(args.icao24)
    elif args.near:
        lat, lon = parse_near(args.near)
        mil_tag = "military " if args.military else ""
        title = f"{mil_tag}aircraft within {args.radius}km of {lat:.3f}, {lon:.3f}"
        hits = near(lat, lon, args.radius, mil_only=args.military)
    else:
        print("usage: flight_lookup.py --callsign X | --icao24 X | --near LAT,LON [--radius KM] [--military]", file=sys.stderr)
        sys.exit(2)

    if args.military and not args.near:
        hits = [ac for ac in hits if ac.is_military()]

    body = format_results(title, hits)
    if args.dry:
        print(body)
    else:
        send_telegram(body)
        print(f"sent: {len(hits)} aircraft")


if __name__ == "__main__":
    main()
