#!/usr/bin/env python3
"""Strange Intel — Morning Brief.

Daily auto-fire at 6:00 AM ET. Consolidates everything into a single digest:

  1. Flushes the hourly scanner queue (any overnight alerts)
  2. Runs carrier_status (all 11 CVNs)
  3. Runs tanker_intel for priority oil thesis topics
  4. Runs full_picture for top-of-mind theaters (Hormuz, Venezuela, Taiwan)
  5. Ships ONE consolidated message to Telegram

Jereme wakes up, has the whole world in one read, one ping.

Usage:
    python morning_brief.py
    python morning_brief.py --dry
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# Sibling tool imports (lazy-safe)
sys.path.insert(0, str(Path(__file__).parent))

TELEGRAM_CHAT_ID = "6583705239"
TG_SEND_BIN = r"C:\Users\ajsup\tools\tg_send.py"

# Which theaters to pull full pictures for at dawn. Kept short — each pull
# costs ~20 seconds of OpenSky + AIS + news fetches. Prioritize by thesis weight.
PRIORITY_TOPICS: tuple[str, ...] = (
    "hormuz",
    "venezuela",
    "taiwan",
)


def _call_carrier_status() -> str:
    import carrier_status
    return carrier_status.build_status()


def _call_tanker_intel(topic: str | None, hours: int = 24) -> str:
    import tanker_intel
    items = tanker_intel.collect(topic, hours=hours)
    return tanker_intel.build_report(topic, items)


def _call_full_picture(topic: str, hours: int = 24) -> str:
    import full_picture
    return full_picture.build_full_picture(topic, hours=hours)


def _call_hourly_digest_drain(truncate: bool) -> str:
    """Read queued alerts, returning digest body. Only truncates if asked."""
    import hourly_digest
    alerts = hourly_digest.load_queue()
    body = hourly_digest.build_digest(alerts)
    if truncate:
        hourly_digest.truncate_queue()
    return body


def build_morning_brief(truncate_queue: bool = True) -> list[str]:
    """Return list of messages (kept under Telegram's 4096 char limit each)."""
    now = datetime.now()
    header = (
        f"\U0001F305 Strange Intel — Morning Brief\n"
        f"{now.strftime('%A %B %d, %Y — %H:%M ET')}\n\n"
    )

    sections: list[tuple[str, str]] = []

    # 1. Overnight scanner digest
    try:
        digest = _call_hourly_digest_drain(truncate=truncate_queue)
        sections.append(("OVERNIGHT ALERTS", digest))
    except Exception as e:
        sections.append(("OVERNIGHT ALERTS", f"(digest drain failed: {e})"))

    # 2. Carrier status
    try:
        carriers = _call_carrier_status()
        sections.append(("CARRIER STRIKE GROUPS", carriers))
    except Exception as e:
        sections.append(("CARRIER STRIKE GROUPS", f"(carrier status failed: {e})"))

    # 3. Priority theater full pictures
    for topic in PRIORITY_TOPICS:
        try:
            fp = _call_full_picture(topic, hours=24)
            sections.append((f"FULL PICTURE — {topic.upper()}", fp))
        except Exception as e:
            sections.append((f"FULL PICTURE — {topic.upper()}", f"(failed: {e})"))

    # Assemble. Telegram cap is 4096; we chunk per section.
    messages: list[str] = [header + "Sections: " + ", ".join(s[0] for s in sections)]
    for title, body in sections:
        block = f"━━━ {title} ━━━\n\n{body}"
        if len(block) > 3800:
            block = block[:3800] + "\n\n[truncated]"
        messages.append(block)
    return messages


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

    messages = build_morning_brief(truncate_queue=not args.dry)

    if args.dry:
        for i, m in enumerate(messages, 1):
            sys.stdout.write(f"\n===== part {i}/{len(messages)} =====\n")
            sys.stdout.write(m + "\n")
        return

    for m in messages:
        send_telegram(m)
    sys.stdout.write(f"morning brief sent: {len(messages)} parts\n")


if __name__ == "__main__":
    main()
