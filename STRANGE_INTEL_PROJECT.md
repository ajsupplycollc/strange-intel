# Strange Intel — SAM Lane Project

**Created:** 2026-04-13
**Owner:** Jereme Strange
**Operator:** Claude Code (voice-to-execution)
**Status:** Phase 1 — dashboard live locally, daily brief fires 6am ET
**Thesis:** Information asymmetry is a business. Strange Intel sits between Tier 3 (alt-data vendors) and Tier 5 (independent sharps) in the information-edge ecosystem.

---

## Why This Works (The Unfair Advantages)

1. **Location unlock.** Miami Gardens zip code. Citadel HQ, Point72, Millennium, Balyasny, Brevan Howard all migrated to South Florida post-2020. Buyers literally live here.
2. **Voice-to-execution.** One-man operation with AI as chief of staff. Zero overhead. Jereme voices thesis → Claude publishes.
3. **Existing tool.** Dashboard already built — live map, OpenSky aircraft, tanker RSS aggregation, military ICAO24 detection, theater panels, daily automated brief.
4. **Pattern recognition.** Jereme already called the North American energy dominance play hours before WSJ confirmed the headline. Proof the thesis engine works.
5. **No paywall on the signal.** Free daily brief = audience flywheel. Paid tiers = interpretation, not data.

---

## 7-Step Sequence (the ONE playbook, this lane)

### Step 1 — Free Daily Brief (current)
- Landing page + email capture (strangeonekenobi.com or subdomain)
- One thesis-first email at 6am ET daily
- Already firing via StrangeIntelMorningBrief scheduled task
- Distribution: email + TikTok + X + Telegram
- **KPI:** 1,000 email subs in 90 days

### Step 2 — Public Track Record
- Pinned log on site: every call with timestamp, source, prediction, outcome
- Hit rate calculated weekly
- This is the unfakeable moat. Tier 5 sharps build this over years — we build it day one.
- **KPI:** 20 logged calls in 30 days, 60%+ hit rate

### Step 3 — Paid Newsletter Tier
- $49/mo pro brief on Substack or direct Stripe
- Deeper analysis, explicit trade ideas, weekly thesis updates
- **KPI:** 500 paid subs in 12 months = $25K/mo recurring

### Step 4 — Private Community
- Telegram channel or Discord included with paid tier
- Weekly voice brief from Jereme, live Q&A
- **KPI:** 70%+ retention monthly

### Step 5 — B2B Dashboard (the real moneymaker)
- Multi-tenant version of the current dashboard
- Sell seats to hedge fund analysts at $5K–$10K/yr
- First 10 customers = door-to-door to Brickell hedge fund offices
- **KPI:** 10 enterprise seats in 6 months = $50K–$100K ARR

### Step 6 — Custom Intel Reports
- $5K–$25K per report, white-labeled
- Clients: family offices, shipping lines, refiners, utilities, insurers
- Voice the thesis → Claude writes overnight → deliver next morning
- **KPI:** 2 custom reports/month by month 9

### Step 7 — Data Licensing (endgame)
- License proprietary feeds: ICAO24 military detection, tanker RSS, thesis engine
- $50K–$500K per client per year
- **KPI:** 3 enterprise licenses by month 18

**18-month ARR target:** $500K–$1M for a one-man operator.

---

## Tech Stack (current)

- **Backend:** FastAPI + uvicorn on :8765 (dashboard/api/main.py)
- **Frontend:** Next.js 15 + react-leaflet + Tailwind (dashboard/web)
- **Data sources:** OpenSky (aircraft), Google News RSS (headlines), tanker_intel RSS scraper, aisstream.io (ships, spotty coverage), flight_lookup (ICAO24 mil detection)
- **Hosting plan:** ajsupplycollc GitHub → Vercel (frontend) + Render free tier or cloudflared tunnel (backend)
- **Domain:** strangeonekenobi.com (Namecheap, DNS to GitHub Pages — to be repointed)
- **Automation:** StrangeIntelMorningBrief scheduled task fires 6am ET daily

---

## Content Engine

Daily brief drives content across channels:
- **Email** — plain text, thesis-first
- **X/Twitter** — thread with key calls + dashboard screenshots
- **TikTok** — 60s voice brief over map footage
- **Instagram/LinkedIn** — carousel of thesis + hit rate
- **Telegram channel** — live alerts

All generated from one voice note. Claude writes, formats, schedules, posts.

---

## Immediate Next Actions (post-clickability fix)

1. Push dashboard repo to `ajsupplycollc/strange-intel`
2. Stand up Render free tier for FastAPI backend
3. Point strangeonekenobi.com → Vercel frontend
4. Build the email capture landing page
5. Set up Substack for the paid tier shell (no paywall yet)
6. Wire public hit-rate log into the dashboard
7. Launch the first 6am brief publicly (currently internal-only)

---

## What This Is NOT

- Not a day-trading business. Trades are marketing for the tool.
- Not a replacement for SAM. It's a new lane inside the ONE playbook.
- Not a competitor to Bloomberg. It's a competitor to Substack newsletters + boutique intel shops.
- Not a new strategy. It's the existing voice-to-execution engine pointed at a new market.

---

## Receipts (proof of thesis validity)

- **2026-04-13 evening:** Jereme called the North American energy dominance play hours before WSJ headline confirmed "US Oil Blockade Is Set to Boost American Exports AND Prices at the Pump"
- **2026-04-12:** Hormuz blockade announced — Strange Intel theater map went live same day
- **Strange Intel dashboard:** 10 theater bboxes, 128+ military aircraft tracked, real-time tanker OSINT, daily automated brief

This is not hypothetical. The tool is live. The thesis is already predicting news cycles.
