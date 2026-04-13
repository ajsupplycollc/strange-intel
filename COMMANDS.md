# Strange Intel — Capabilities Map

**How to use this: don't memorize anything.** Just say what you want in your own words. Claude interprets the voice note, figures out which tool(s) apply, runs them, and reports back. This doc is a map of what's wired up, not a phrase list.

## What Claude can do right now

### Topical intel briefs (Phase 2a — LIVE)
Pull and summarize fresh news on any topic, any time window. Auto-dedups, ranks by source, saves archive.

**Things you can say that will trigger this:**
- "Look into Anduril"
- "What's happening with Venezuela"
- "Catch me up on Hormuz"
- "Give me the picture on Taiwan Strait"
- "Anything new on Greater North America"
- "Deep dive on fusion breakthroughs"

Any of those → Claude runs `brief.py` with the right topic and window, ships the result to Telegram. No magic phrase needed.

**Time window inference:**
- "quick", "hot", "right now", "latest" → 12h
- default (no qualifier) → 48h
- "this week", "deep dive", "full picture" → 168h

### Running scanners (LIVE — automatic)
Two scanners running in the background, alerting Telegram when new stories drop:

1. **Crypto narrative scanner** — 7 categories (tariff, geopolitical, Greater North America, Trump political, monetary, crypto regulation, energy, quantum). Runs every 15 min. 🚨 emoji.
2. **Defense scanner** — 6 categories (US operations, hemispheric, Iran/Hormuz, China/Taiwan, Russia/Ukraine, defense tech). Runs every 30 min. 🛡 emoji.

**Things you can say:**
- "Check the scanners" → I verify both running, last run times
- "Anything hot" → I pull latest alerts from both scanner logs
- "Pause the scanners" / "resume the scanners" → task scheduler control

## Phase 2b — NEXT (on greenlight)

### Flight tracking (OpenSky Network — free, legal)
- "Track that tail number ____"
- "What's in the sky over ____"
- "Any military aircraft near ____ right now"
- "Where is [callsign]"

### Ship tracking
- "Check the USS Nimitz"
- "Where are the carrier groups"
- "Any unusual naval movement in the Taiwan Strait"

### Cross-tool intel briefs
- "Full picture on Venezuela" → news brief + any flights over VZ + any ships off the coast, all in one

## Phase 3 — FUTURE

### Scheduled recurring briefs
- "Brief me on Venezuela every Monday morning"
- "Daily summary of Greater North America movements"

### Contrarian / steelman mode
- "What's the case against the Hormuz blockade holding"
- "What would invalidate the Greater North America thesis"

### Multi-scanner correlation
- "What's moving right now across all scanners"

## Architecture reminder

```
Jereme voice note
    ↓
Telegram → Claude (interpretation layer)
    ↓
Claude picks tool(s): brief.py, scanner_status, flight_lookup, ship_lookup, correlator
    ↓
Tool runs, returns structured result
    ↓
Claude ships back to Telegram (text + voice note)
```

No magic phrases. Just talk. Claude routes.
