#!/usr/bin/env python3
"""Strange Intel — Dashboard API.

FastAPI wrapper around the existing strange_intel python tools. The Next.js
frontend calls these endpoints for live data.

Run:
    uvicorn main:app --reload --port 8765
    # or
    python main.py
"""
from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

TOOLS_DIR = Path(r"C:\Users\ajsup\strange_intel\tools")
QUEUE_PATH = Path(r"C:\Users\ajsup\strange_intel\digest_queue.jsonl")
sys.path.insert(0, str(TOOLS_DIR))

# Expanded military ICAO24 hex ranges (ADSB-exchange community-maintained list).
# Each entry: (lo_hex, hi_hex, country)
MIL_ICAO_RANGES: tuple[tuple[int, int, str], ...] = (
    (0xADF7C8, 0xAFFFFF, "US"),      # US military range
    (0xAE0000, 0xAFFFFF, "US"),      # US military block
    (0x43C000, 0x43FFFF, "UK"),      # UK military
    (0x3EA000, 0x3EBFFF, "DE"),      # German military
    (0x3B7000, 0x3B7FFF, "FR"),      # French military
    (0x33FF00, 0x33FFFF, "IT"),      # Italian mil
    (0x2D2D00, 0x2D2DFF, "ES"),      # Spanish mil
    (0x710BE0, 0x710BFF, "CN"),      # PLA hint
    (0x738A00, 0x738FFF, "IR"),      # Iranian IRGC/IRIAF
    (0x71BC00, 0x71BC0F, "KR"),      # ROKAF range sample
)

# Expanded mil callsign prefixes
MIL_PREFIXES_EXTRA = (
    "RCH", "REACH", "GRIM", "DOOM", "SPAR", "NAVY", "CNV",
    "MC", "PAT", "SAM", "HERKY", "TREK", "JACK", "KING",
    "VIVI", "SLAM", "NINJA", "BONE", "RATCH", "SNTRY",
    "LOBO", "BLUE", "BLOCK", "COBRA", "RAIDR", "NATO",
    "CFC", "ASCOT", "HKY", "GULF", "GND", "AF1", "AF2",
    "IAM", "ITA", "RFR", "CHROME", "KILO", "MOOSE", "MC1",
    "EYES", "SHELL", "TORA", "RESUE", "DRAGO", "REDEYE",
)


def _icao24_is_mil(icao24: str) -> bool:
    if not icao24:
        return False
    try:
        h = int(icao24, 16)
    except ValueError:
        return False
    return any(lo <= h <= hi for lo, hi, _c in MIL_ICAO_RANGES)


def _callsign_is_mil(callsign: str) -> bool:
    if not callsign:
        return False
    cs = callsign.upper().strip()
    return any(cs.startswith(p) for p in MIL_PREFIXES_EXTRA)


def is_military(icao24: str, callsign: str) -> bool:
    return _icao24_is_mil(icao24) or _callsign_is_mil(callsign)

app = FastAPI(title="Strange Intel API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─── TTL cache ────────────────────────────────────────────────────────────────

@dataclass
class CacheEntry:
    value: Any
    expires_at: float


_cache: dict[str, CacheEntry] = {}


def cached(key: str, ttl_seconds: int, builder: Callable[[], Any]) -> Any:
    now = time.time()
    hit = _cache.get(key)
    if hit and hit.expires_at > now:
        return hit.value
    value = builder()
    _cache[key] = CacheEntry(value=value, expires_at=now + ttl_seconds)
    return value


# ─── Models ───────────────────────────────────────────────────────────────────

class Headline(BaseModel):
    source: str
    title: str
    url: str
    ts: str | None = None


class TopicPayload(BaseModel):
    topic: str
    label: str
    text: str
    generated_at: str


class AlertRow(BaseModel):
    ts: str
    source: str
    summary: str
    full_text: str


# ─── Endpoints ────────────────────────────────────────────────────────────────

@app.get("/")
def root() -> dict[str, Any]:
    return {
        "name": "Strange Intel API",
        "endpoints": [
            "/api/health",
            "/api/digest",
            "/api/carrier_status",
            "/api/full_picture/{topic}",
            "/api/tanker_intel",
            "/api/scanner_status",
            "/api/topics",
        ],
    }


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "now": datetime.now().isoformat(),
        "queue_size": _count_queue(),
        "cache_keys": list(_cache.keys()),
    }


@app.get("/api/topics")
def topics() -> dict[str, Any]:
    import ship_lookup
    return {
        "topics": [
            {
                "key": k,
                "label": v[4],
                "thesis": v[5],
                "bbox": list(v[:4]),
            }
            for k, v in ship_lookup.TOPIC_BBOXES.items()
        ]
    }


@app.get("/api/digest")
def digest() -> dict[str, Any]:
    """Return queued alerts without draining. Live feed for the dashboard."""
    alerts = _load_queue()
    rows = [
        AlertRow(
            ts=a["ts"],
            source=a.get("source", "unknown"),
            summary=_summarize(a.get("text", "")),
            full_text=a.get("text", ""),
        ).model_dump()
        for a in alerts
    ]
    return {"count": len(rows), "alerts": rows}


@app.get("/api/carrier_status")
def carrier_status() -> dict[str, Any]:
    def build() -> dict[str, Any]:
        import carrier_status as cs
        text = cs.build_status()
        return {
            "text": text,
            "generated_at": datetime.now().isoformat(),
        }

    return cached("carrier_status", ttl_seconds=1800, builder=build)


@app.get("/api/full_picture/{topic}")
def full_picture(topic: str, hours: int = 24) -> TopicPayload:
    def build() -> TopicPayload:
        import full_picture as fp
        text = fp.build_full_picture(topic, hours=hours)
        return TopicPayload(
            topic=topic,
            label=topic.replace("_", " ").title(),
            text=text,
            generated_at=datetime.now().isoformat(),
        )

    try:
        return cached(f"full_picture:{topic}:{hours}", ttl_seconds=900, builder=build)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}")


@app.get("/api/tanker_intel")
def tanker_intel(topic: str | None = None, hours: int = 24) -> dict[str, Any]:
    def build() -> dict[str, Any]:
        import tanker_intel as ti
        items = ti.collect(topic, hours=hours)
        def as_row(it: Any) -> dict[str, Any]:
            if isinstance(it, dict):
                return {
                    "title": it.get("title", ""),
                    "source": it.get("source") or it.get("_feed", ""),
                    "url": it.get("link", "") or it.get("url", ""),
                    "published": it.get("pub") or it.get("published"),
                }
            return {
                "title": getattr(it, "title", ""),
                "source": getattr(it, "source", ""),
                "url": getattr(it, "url", "") or getattr(it, "link", ""),
                "published": None,
            }

        return {
            "topic": topic or "global",
            "count": len(items),
            "items": [as_row(it) for it in items],
            "generated_at": datetime.now().isoformat(),
        }

    key = f"tanker:{topic}:{hours}"
    try:
        return cached(key, ttl_seconds=600, builder=build)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}")


@app.get("/api/live/aircraft")
def live_aircraft(topic: str | None = None, military_only: bool = False) -> dict[str, Any]:
    """Live aircraft snapshot from OpenSky. Bounded to a theater bbox if given."""

    def build() -> dict[str, Any]:
        import flight_lookup as fl
        import ship_lookup as sl

        hits: list[Any] = []
        if topic == "world":
            # Full /states/all — ~15k aircraft globally. Cache hard.
            label = "world"
            data = fl.fetch(f"{fl.OPENSKY_BASE}/states/all")
            states = data.get("states") or []
            hits = [fl.Aircraft.from_state(s) for s in states]
        elif topic and topic != "global" and topic in sl.TOPIC_BBOXES:
            lat_min, lon_min, lat_max, lon_max, label, _thesis = sl.TOPIC_BBOXES[topic]
            hits = fl.all_states_bbox(lat_min, lon_min, lat_max, lon_max)
        else:
            # Global = union of all 10 theater bboxes (keeps OpenSky calls small)
            label = "global"
            seen: set[str] = set()
            for _k, v in sl.TOPIC_BBOXES.items():
                lamin, lomin, lamax, lomax = v[0], v[1], v[2], v[3]
                try:
                    for ac in fl.all_states_bbox(lamin, lomin, lamax, lomax):
                        if ac.icao24 in seen:
                            continue
                        seen.add(ac.icao24)
                        hits.append(ac)
                except Exception:
                    continue
        out = []
        for ac in hits:
            if ac.lat is None or ac.lon is None:
                continue
            mil = is_military(ac.icao24, ac.callsign)
            if military_only and not mil:
                continue
            out.append({
                "icao24": ac.icao24,
                "callsign": ac.callsign,
                "country": ac.country,
                "lat": ac.lat,
                "lon": ac.lon,
                "alt_m": ac.alt_m,
                "heading": ac.heading_deg,
                "speed_ms": ac.velocity_ms,
                "on_ground": ac.on_ground,
                "is_military": mil,
            })
        return {
            "topic": topic or "global",
            "label": label,
            "count": len(out),
            "aircraft": out,
            "generated_at": datetime.now().isoformat(),
        }

    key = f"aircraft:{topic}:{military_only}"
    ttl = 120 if topic == "world" else 45
    try:
        return cached(key, ttl_seconds=ttl, builder=build)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}")


@app.get("/api/live/ships")
def live_ships(topic: str, seconds: int = 12) -> dict[str, Any]:
    """Live AIS ship snapshot from aisstream.io. Coverage is spotty — Persian Gulf dark."""
    import asyncio

    def build() -> dict[str, Any]:
        import ship_lookup as sl
        api_key = sl.load_api_key()
        if not api_key:
            return {"topic": topic, "error": "no aisstream api key", "ships": []}
        hit = sl.TOPIC_BBOXES.get(topic)
        if not hit:
            return {"topic": topic, "error": f"unknown topic {topic}", "ships": []}
        lat_min, lon_min, lat_max, lon_max, label, _thesis = hit
        ships = asyncio.run(
            sl.collect_ships(api_key, (lat_min, lon_min, lat_max, lon_max), seconds)
        )
        out = []
        for s in ships.values():
            if s.lat is None or s.lon is None:
                continue
            out.append({
                "mmsi": s.mmsi,
                "name": s.name or f"MMSI {s.mmsi}",
                "type": s.type_label(),
                "is_tanker": s.is_tanker(),
                "lat": s.lat,
                "lon": s.lon,
                "sog": s.sog_knots,
                "cog": s.cog_deg,
                "destination": s.destination,
            })
        return {
            "topic": topic,
            "label": label,
            "count": len(out),
            "ships": out,
            "generated_at": datetime.now().isoformat(),
        }

    key = f"ships:{topic}:{seconds}"
    try:
        return cached(key, ttl_seconds=300, builder=build)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}")


@app.get("/api/scanner_status")
def scanner_status() -> dict[str, Any]:
    def build() -> dict[str, Any]:
        import scanner_status as ss
        return {
            "text": ss.build_status(),
            "generated_at": datetime.now().isoformat(),
        }

    return cached("scanner_status", ttl_seconds=120, builder=build)


# ─── helpers ──────────────────────────────────────────────────────────────────

def _load_queue() -> list[dict[str, Any]]:
    if not QUEUE_PATH.exists():
        return []
    out: list[dict[str, Any]] = []
    for line in QUEUE_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out


def _count_queue() -> int:
    return len(_load_queue())


def _summarize(text: str) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return "(empty)"
    header = lines[0].lstrip("\U0001F6A8\U0001F6E1 ").strip()
    for ln in lines[1:]:
        if ln.startswith(("1.", "-", "•", "*")) or len(ln) > 20:
            body = ln.lstrip("1234567890.-•* ").strip()
            return f"{header}: {body[:140]}"
    return header


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8765)
