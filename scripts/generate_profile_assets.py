#!/usr/bin/env python3
"""Generate data-driven SVG assets for the bhanu2314578-tech profile README.

Uses only Python's standard library and GitHub's public REST API. Set
GITHUB_TOKEN to improve rate limits; the workflow uses its repository token.
"""

from __future__ import annotations

import html
import json
import os
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

USERNAME = os.getenv("GITHUB_USERNAME", "bhanu2314578-tech")
API_ROOT = "https://api.github.com"
OUTPUT_DIR = Path(__file__).resolve().parents[1] / "generated"
BG = "#10070C"
PANEL = "#190B12"
PANEL_ALT = "#230D18"
ACCENT = "#701A3D"
ROSE = "#C77B9B"
PALE = "#E5B5C7"
WHITE = "#F8F0F3"
MUTED = "#B99AA7"


def api_get(path: str) -> Any:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "bhanu-profile-dashboard/1.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = os.getenv("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(f"{API_ROOT}{path}", headers=headers)
    try:
        with urlopen(request, timeout=25) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:400]
        raise RuntimeError(f"GitHub API returned HTTP {exc.code} for {path}: {body}") from exc
    except (URLError, TimeoutError) as exc:
        raise RuntimeError(f"Could not reach GitHub API for {path}: {exc}") from exc


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def fmt_number(value: int) -> str:
    return f"{value:,}"


def get_repositories() -> list[dict[str, Any]]:
    # The account currently has fewer than 100 public repositories; pagination
    # is retained so the generator continues to work as the profile grows.
    repositories: list[dict[str, Any]] = []
    page = 1
    while page <= 10:
        batch = api_get(f"/users/{USERNAME}/repos?per_page=100&sort=updated&type=owner&page={page}")
        if not isinstance(batch, list):
            raise RuntimeError("Unexpected response while listing public repositories")
        repositories.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return repositories


def summarize_event(event: dict[str, Any]) -> str:
    event_type = event.get("type", "Activity") or "Activity"
    payload = event.get("payload") or {}
    if event_type == "PushEvent":
        count = len(payload.get("commits") or [])
        return f"Pushed {count} commit{'s' if count != 1 else ''}"
    if event_type == "CreateEvent":
        ref_type = payload.get("ref_type", "resource")
        ref = payload.get("ref") or payload.get("master_branch") or ""
        return f"Created {ref_type}" + (f": {ref}" if ref else "")
    if event_type == "PullRequestEvent":
        action = payload.get("action", "updated")
        number = (payload.get("pull_request") or {}).get("number")
        return f"{action.title()} pull request" + (f" #{number}" if number else "")
    if event_type == "IssuesEvent":
        action = payload.get("action", "updated")
        number = (payload.get("issue") or {}).get("number")
        return f"{action.title()} issue" + (f" #{number}" if number else "")
    if event_type == "IssueCommentEvent":
        number = (payload.get("issue") or {}).get("number")
        return "Commented on issue/PR" + (f" #{number}" if number else "")
    if event_type == "WatchEvent":
        return "Starred a repository"
    if event_type == "ForkEvent":
        return "Forked a repository"
    if event_type == "ReleaseEvent":
        tag = (payload.get("release") or {}).get("tag_name")
        return "Published a release" + (f": {tag}" if tag else "")
    return f"{event_type.removesuffix('Event')} activity"


def build_dashboard(profile: dict[str, Any], repos: list[dict[str, Any]]) -> str:
    total_stars = sum(int(repo.get("stargazers_count") or 0) for repo in repos)
    total_forks = sum(int(repo.get("forks_count") or 0) for repo in repos)
    language_bytes: Counter[str] = Counter()

    # GitHub's /languages endpoint gives byte counts and is more meaningful
    # than counting each repository's primary language once.
    for repo in repos:
        full_name = repo.get("full_name")
        if not full_name:
            continue
        try:
            languages = api_get(f"/repos/{full_name}/languages")
            if isinstance(languages, dict):
                language_bytes.update({str(k): int(v) for k, v in languages.items()})
        except RuntimeError as exc:
            # One inaccessible/deleted repo must not prevent the public profile
            # dashboard from refreshing. Other repositories still contribute.
            print(f"Warning: skipping language data for {full_name}: {exc}", file=sys.stderr)
            time.sleep(0.15)

    top_languages = language_bytes.most_common(6)
    total_bytes = sum(language_bytes.values()) or 1
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    stats = [
        ("PUBLIC REPOSITORIES", fmt_number(int(profile.get("public_repos") or len(repos)))),
        ("PUBLIC STARS", fmt_number(total_stars)),
        ("FOLLOWERS", fmt_number(int(profile.get("followers") or 0))),
        ("FORKS RECEIVED", fmt_number(total_forks)),
    ]

    cards = []
    for index, (label, value) in enumerate(stats):
        x = 48 + index * 278
        cards.append(
            f'<rect x="{x}" y="104" width="254" height="92" rx="14" fill="{PANEL_ALT}" stroke="{ACCENT}" stroke-opacity=".7"/>'
            f'<text x="{x + 18}" y="137" fill="{MUTED}" font-size="12" letter-spacing="1.6">{esc(label)}</text>'
            f'<text x="{x + 18}" y="175" fill="{WHITE}" font-size="30" font-weight="700">{esc(value)}</text>'
        )

    bars = []
    palette = [ROSE, PALE, "#A94D71", "#8C3D5D", "#D99AB3", "#6F5360"]
    for index, (language, amount) in enumerate(top_languages):
        y = 253 + index * 19
        percent = amount / total_bytes * 100
        bar_width = max(4, 430 * percent / 100)
        color = palette[index % len(palette)]
        bars.append(
            f'<text x="50" y="{y}" fill="{WHITE}" font-size="12">{esc(language)}</text>'
            f'<rect x="180" y="{y - 10}" width="430" height="8" rx="4" fill="#3A202B"/>'
            f'<rect x="180" y="{y - 10}" width="{bar_width:.1f}" height="8" rx="4" fill="{color}"/>'
            f'<text x="628" y="{y}" fill="{MUTED}" font-size="11">{percent:.1f}%</text>'
        )
    if not bars:
        bars.append(f'<text x="50" y="255" fill="{MUTED}" font-size="13">Language data is not available yet.</text>')

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 390" role="img" aria-labelledby="title desc">
<title id="title">Bhanu's GitHub profile dashboard</title>
<desc id="desc">Automatically refreshed public repository, star, follower, fork and programming language statistics for {esc(USERNAME)}.</desc>
<defs><linearGradient id="wash" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{BG}"/><stop offset="1" stop-color="#2B0C1B"/></linearGradient></defs>
<rect width="1200" height="390" rx="18" fill="url(#wash)" stroke="{ACCENT}" stroke-opacity=".8"/>
<text x="48" y="48" fill="{PALE}" font-size="12" letter-spacing="3">BHANU.DEV  /  LIVE PROFILE SNAPSHOT</text>
<text x="48" y="78" fill="{WHITE}" font-size="22" font-weight="700">Developer analytics</text>
<text x="1150" y="48" text-anchor="end" fill="{MUTED}" font-size="11">UPDATED {esc(now)}</text>
{''.join(cards)}
<text x="48" y="229" fill="{PALE}" font-size="12" letter-spacing="2">LANGUAGE DISTRIBUTION  /  BY CODE BYTES</text>
{''.join(bars)}
<text x="1150" y="366" text-anchor="end" fill="{MUTED}" font-size="10">PUBLIC GITHUB DATA · MAY LAG BY 24 HOURS</text>
</svg>'''


def build_activity(events: list[dict[str, Any]]) -> str:
    usable = [event for event in events if event.get("repo", {}).get("name")][:5]
    height = max(190, 108 + len(usable) * 52)
    rows = []
    for index, event in enumerate(usable):
        repo = (event.get("repo") or {}).get("name", "Unknown repository")
        detail = summarize_event(event)
        created = event.get("created_at", "")
        try:
            when = datetime.fromisoformat(created.replace("Z", "+00:00")).strftime("%d %b %Y · %H:%M UTC")
        except ValueError:
            when = "Recent public activity"
        y = 104 + index * 52
        rows.append(
            f'<circle cx="61" cy="{y - 4}" r="5" fill="{ROSE}"/>'
            f'<text x="82" y="{y}" fill="{WHITE}" font-size="14" font-weight="700">{esc(detail[:76])}</text>'
            f'<text x="82" y="{y + 19}" fill="{PALE}" font-size="12">{esc(repo[:78])}</text>'
            f'<text x="1140" y="{y}" text-anchor="end" fill="{MUTED}" font-size="11">{esc(when)}</text>'
        )
    if not rows:
        rows.append(f'<text x="60" y="112" fill="{MUTED}" font-size="14">No recent public events were returned by GitHub. Check back after your next public activity.</text>')

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 {height}" role="img" aria-labelledby="title desc">
<title id="title">Recent public GitHub activity</title>
<desc id="desc">Up to five most recent public GitHub events for {esc(USERNAME)}.</desc>
<rect width="1200" height="{height}" rx="18" fill="{BG}" stroke="{ACCENT}" stroke-opacity=".8"/>
<text x="48" y="48" fill="{PALE}" font-size="12" letter-spacing="3">ACTIVITY STREAM  /  PUBLIC EVENTS</text>
<text x="48" y="76" fill="{WHITE}" font-size="22" font-weight="700">Recent activity</text>
<path d="M61 94V{height - 26}" stroke="{ACCENT}" stroke-width="2" stroke-opacity=".8"/>
{''.join(rows)}
<text x="1145" y="{height - 14}" text-anchor="end" fill="{MUTED}" font-size="10">SOURCE: GITHUB PUBLIC EVENTS API · UP TO 90 DAYS</text>
</svg>'''


def write_if_changed(path: Path, content: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    old = path.read_text(encoding="utf-8") if path.exists() else None
    if old == content:
        print(f"Unchanged: {path.relative_to(OUTPUT_DIR.parent)}")
        return False
    path.write_text(content, encoding="utf-8")
    print(f"Updated: {path.relative_to(OUTPUT_DIR.parent)}")
    return True


def main() -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    profile = api_get(f"/users/{USERNAME}")
    repos = get_repositories()
    events = api_get(f"/users/{USERNAME}/events/public?per_page=30")
    if not isinstance(events, list):
        events = []
    changed = False
    changed |= write_if_changed(OUTPUT_DIR / "profile-dashboard.svg", build_dashboard(profile, repos))
    changed |= write_if_changed(OUTPUT_DIR / "recent-activity.svg", build_activity(events))
    print("Profile assets refreshed." if changed else "Profile assets are already up to date.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # leave tracked assets untouched if a required API call fails
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
