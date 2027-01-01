"""Send one JST-day summary instead of mailing every scrape failure."""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from arakawa_config import JST, TO_EMAIL
from arakawa_gmail import create_message, get_service, send_message

API = "https://api.github.com"
WORKFLOW_FILE = "notify.yml"
MARKER = Path(".daily-summary/sent")
SCAN_JOB = "run"
FAILED_CONCLUSIONS = {"failure", "cancelled", "timed_out", "startup_failure"}


def yesterday_jst(now: datetime | None = None):
    now = now or datetime.now(JST)
    return now.astimezone(JST).date() - timedelta(days=1)


def day_bounds(day) -> tuple[str, str]:
    start = datetime(day.year, day.month, day.day, tzinfo=JST).astimezone(timezone.utc)
    end = start + timedelta(days=1) - timedelta(seconds=1)
    return start.strftime("%Y-%m-%dT%H:%M:%SZ"), end.strftime("%Y-%m-%dT%H:%M:%SZ")


def github_get(url: str, token: str) -> dict:
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "User-Agent": "arakawa-bot-daily-summary",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub GET failed ({exc.code})") from None


def workflow_runs(repository: str, token: str, day, getter=github_get) -> list[dict]:
    start, end = day_bounds(day)
    runs = []
    page = 1
    while True:
        query = urllib.parse.urlencode({
            "created": f"{start}..{end}",
            "per_page": 100,
            "page": page,
        })
        payload = getter(
            f"{API}/repos/{repository}/actions/workflows/{WORKFLOW_FILE}/runs?{query}",
            token,
        )
        batch = payload.get("workflow_runs") or []
        runs.extend(batch)
        if len(batch) < 100:
            return runs
        page += 1


def scan_conclusion(repository: str, token: str, run_id, getter=github_get) -> str | None:
    payload = getter(f"{API}/repos/{repository}/actions/runs/{run_id}/jobs?per_page=20", token)
    for job in payload.get("jobs") or []:
        if job.get("name") == SCAN_JOB:
            conclusion = job.get("conclusion")
            if conclusion in (None, "skipped"):
                return None
            return conclusion
    return None


def count_scans(repository: str, token: str, day, getter=github_get) -> dict:
    success = failure = 0
    for run in workflow_runs(repository, token, day, getter):
        conclusion = scan_conclusion(repository, token, run["id"], getter)
        if conclusion == "success":
            success += 1
        elif conclusion in FAILED_CONCLUSIONS:
            failure += 1
    return {"executed": success + failure, "success": success, "failure": failure}


def summary_body(day, counts: dict) -> str:
    return (
        f"{day.isoformat()} の実行結果\n\n"
        f"実行: {counts['executed']}\n"
        f"成功: {counts['success']}\n"
        f"失敗: {counts['failure']}\n"
    )


def already_sent(day) -> bool:
    return MARKER.is_file() and MARKER.read_text(encoding="utf-8").strip() == day.isoformat()


def mark_sent(day) -> None:
    MARKER.parent.mkdir(parents=True, exist_ok=True)
    MARKER.write_text(day.isoformat() + "\n", encoding="utf-8")


def main() -> int:
    day = yesterday_jst()
    if already_sent(day):
        print(f"daily summary for {day.isoformat()} already sent", flush=True)
        return 0
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    if not token or "/" not in repository:
        raise RuntimeError("GitHub token and repository are required for the daily summary")
    counts = count_scans(repository, token, day)
    service = get_service()
    subject = f"【日次】荒川区テニスコート {day.isoformat()} 実行結果"
    send_message(service, "me", create_message(TO_EMAIL, subject, summary_body(day, counts)))
    mark_sent(day)
    print(f"sent daily summary for {day.isoformat()}: {counts}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
