#!/usr/bin/env python3
"""Strange Intel — Hourly Digest Drainer.

Reads queued alerts from both scanners (crypto narrative + defense), bundles
them into one consolidated Telegram message, fires it, and truncates the queue.

Scanners no longer push directly to Telegram — they append JSONL entries to
digest_queue.jsonl. This script runs hourly via schtasks.

Usage:
    python hourly_digest.py
    python hourly_digest.py --dry   # print, don't send, don't truncate
"""
from __future__ import annotations

import argparse
import io
import json
import subprocess
import sys
from collections import defaultdict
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
QUEUE_PATH = Path(r"C:\Users\ajsup\strange_intel\digest_queue.jsonl")

SOURCE_EMOJI = {
    "crypto": "\U0001F6A8",
    "defense": "\U0001F6E1",
}
SOURCE_LABEL = {
    "crypto": "Crypto Narrative",
    "defense": "Defense",
}
MAX_ALERTS_PER_SOURCE = 10  # cap to keep message readable


@dataclass(frozen=True)
class Alert:
    ts: datetime
    source: str
    text: str


def load_queue() -> list[Alert]:
    if not QUEUE_PATH.exists():
        return []
    out: list[Alert] = []
    for line in QUEUE_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            data = json.loads(line)
            out.append(Alert(
                ts=datetime.fromisoformat(data["ts"]),
                source=data.get("source", "unknown"),
                text=data.get("text", ""),
            ))
        except Exception:
            continue
    return out


def truncate_queue() -> None:
    if QUEUE_PATH.exists():
        QUEUE_PATH.write_text("", encoding="utf-8")


def summarize_alert(text: str) -> str:
    """Pull the first meaningful content line from a scanner alert body.

    Scanner alerts are multi-line with a header like '🚨 Crypto Narrative —
    geopolitical' followed by headlines. We want the category + first headline.
    """
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return "(empty alert)"
    header = lines[0].lstrip("\U0001F6A8\U0001F6E1 ").strip()
    # First non-header line with actual content (numbered or bulleted)
    for ln in lines[1:]:
        if ln.startswith(("1.", "-", "•", "*")) or len(ln) > 20:
            body = ln.lstrip("1234567890.-•* ").strip()
            return f"{header}: {body[:120]}"
    return header


def build_digest(alerts: list[Alert]) -> str:
    now = datetime.now()
    if not alerts:
        return (
            "\U0001F4DD Strange Intel Hourly Digest\n\n"
            "Queue empty. No new alerts this hour.\n\n"
            f"Generated: {now.strftime('%Y-%m-%d %H:%M')}"
        )

    by_source: dict[str, list[Alert]] = defaultdict(list)
    for a in alerts:
        by_source[a.source].append(a)

    window_start = min(a.ts for a in alerts)
    lines = ["\U0001F4DD Strange Intel Hourly Digest", ""]
    lines.append(
        f"Window: {window_start.strftime('%H:%M')} → {now.strftime('%H:%M')}  "
        f"|  {len(alerts)} alerts queued"
    )
    lines.append("")

    for source in ("defense", "crypto"):
        bucket = by_source.get(source, [])
        if not bucket:
            continue
        emoji = SOURCE_EMOJI.get(source, "•")
        label = SOURCE_LABEL.get(source, source)
        lines.append(f"{emoji} {label} ({len(bucket)})")
        shown = bucket[:MAX_ALERTS_PER_SOURCE]
        for a in shown:
            lines.append(f"  [{a.ts.strftime('%H:%M')}] {summarize_alert(a.text)}")
        if len(bucket) > MAX_ALERTS_PER_SOURCE:
            lines.append(f"  ... +{len(bucket) - MAX_ALERTS_PER_SOURCE} more")
        lines.append("")

    lines.append("Ask 'pull full alerts' to see raw bodies.")
    lines.append(f"Generated: {now.strftime('%Y-%m-%d %H:%M')}")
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

    alerts = load_queue()
    body = build_digest(alerts)

    if args.dry:
        sys.stdout.write(body + "\n")
        sys.stdout.write(f"\n(queue has {len(alerts)} entries, not truncating)\n")
        return

    # Only fire to Telegram if we actually have alerts. Silence is golden.
    if alerts:
        send_telegram(body)
        sys.stdout.write(f"digest sent: {len(alerts)} alerts\n")
    else:
        sys.stdout.write("digest: queue empty, no send\n")
    truncate_queue()


if __name__ == "__main__":
    main()
