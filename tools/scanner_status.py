#!/usr/bin/env python3
"""Strange Intel — Scanner Status Health Check.

Reports on both running scanners (crypto narrative + defense). Parses their
logs for last run time, alert counts, errors. Confirms schtasks registration.

Usage:
    python scanner_status.py
    python scanner_status.py --dry
"""
from __future__ import annotations

import argparse
import io
import re
import subprocess
import sys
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

LOG_TS_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]")


@dataclass(frozen=True)
class Scanner:
    key: str
    label: str
    log_path: Path
    task_name: str
    emoji: str


SCANNERS: tuple[Scanner, ...] = (
    Scanner(
        key="crypto",
        label="Crypto Narrative Scanner",
        log_path=Path(r"C:\Users\ajsup\crypto_scanner\scanner.log"),
        task_name="StrangeNarrativeScanner",
        emoji="\U0001F6A8",
    ),
    Scanner(
        key="defense",
        label="Defense Scanner",
        log_path=Path(r"C:\Users\ajsup\strange_intel\defense.log"),
        task_name="StrangeIntelDefenseScanner",
        emoji="\U0001F6E1",
    ),
)


def tail(path: Path, n: int = 200) -> list[str]:
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return lines[-n:]


def parse_last_run(lines: list[str]) -> tuple[datetime | None, str | None]:
    for line in reversed(lines):
        if "scan complete" in line:
            m = LOG_TS_RE.match(line)
            if m:
                return datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"), line
    return None, None


def count_recent_alerts(lines: list[str], last_run: datetime | None) -> int:
    if not last_run:
        return 0
    count = 0
    for line in reversed(lines):
        m = LOG_TS_RE.match(line)
        if not m:
            continue
        ts = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
        if (last_run - ts).total_seconds() > 3600:
            break
        if "alert:" in line:
            count += 1
    return count


def count_errors(lines: list[str]) -> int:
    return sum(1 for line in lines if "failed" in line.lower() or "error" in line.lower())


def task_registered(task_name: str) -> bool:
    try:
        r = subprocess.run(
            ["schtasks", "/Query", "/TN", task_name],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return r.returncode == 0
    except Exception:
        return False


def humanize_age(dt: datetime | None) -> str:
    if not dt:
        return "never"
    delta = datetime.now() - dt
    mins = int(delta.total_seconds() // 60)
    if mins < 1:
        return "just now"
    if mins < 60:
        return f"{mins}m ago"
    hours = mins // 60
    if hours < 24:
        return f"{hours}h{mins % 60:02d}m ago"
    return f"{hours // 24}d ago"


def build_status() -> str:
    lines = ["\U0001F6E1 Strange Intel — Scanner Health Check", ""]
    for s in SCANNERS:
        log_lines = tail(s.log_path, n=300)
        last_run, last_line = parse_last_run(log_lines)
        recent_alerts = count_recent_alerts(log_lines, last_run)
        error_count = count_errors(log_lines[-50:])
        registered = task_registered(s.task_name)

        lines.append(f"{s.emoji} {s.label}")
        lines.append(f"  task: {s.task_name} — {'registered' if registered else 'MISSING'}")
        lines.append(f"  last run: {humanize_age(last_run)}")
        if last_line:
            summary = last_line.split("] ", 1)[-1] if "] " in last_line else last_line
            lines.append(f"  {summary}")
        if recent_alerts:
            lines.append(f"  alerts in last run: {recent_alerts}")
        if error_count:
            lines.append(f"  \u26A0 {error_count} errors/failures in last 50 log lines")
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
        sys.stdout.write(body + "\n")
    else:
        send_telegram(body)
        sys.stdout.write("scanner status sent\n")


if __name__ == "__main__":
    main()
