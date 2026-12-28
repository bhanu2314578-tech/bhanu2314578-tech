#!/usr/bin/env python3
"""Generate profile SVGs from GitHub's public REST and contribution APIs."""

from __future__ import annotations

import html
import json
import os
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT_DIR = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT_DIR / "generated"
PROJECTS_FILE = ROOT_DIR / "config" / "featured-projects.json"
USERNAME = os.getenv("GITHUB_USERNAME", "bhanu2314578-tech")
API_ROOT = "https://api.github.com"

BG = "#10070C"
PANEL = "#190B12"
PANEL_ALT = "#230D18"
BURGUNDY = "#451126"
ACCENT = "#701A3D"
ROSE = "#C77B9B"
PALE = "#E5B5C7"
WHITE = "#F8F0F3"
MUTED = "#B99AA7"
LANGUAGE_COLORS = [ROSE, PALE, "#A94D71", "#8C3D5D", "#D99AB3", "#6F5360", "#BB7894", "#573044"]


class GitHubAPIError(RuntimeError):
    """An API request failed or returned an unexpected response."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def _request_json(path: str, token: str, payload: dict[str, Any] | None = None) -> Any:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "bhanu-profile-dashboard/2.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = Request(f"{API_ROOT}{path}", data=data, headers=headers)
    try:
        with urlopen(request, timeout=25) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise GitHubAPIError(
            f"GitHub API request failed with HTTP {exc.code}: {path}",
            status_code=exc.code,
        ) from None
    except (URLError, TimeoutError) as exc:
        raise GitHubAPIError(f"Could not reach GitHub API for {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise GitHubAPIError(f"GitHub API returned invalid JSON for {path}") from exc


def api_get(path: str) -> Any:
    token = os.getenv("GITHUB_TOKEN") or os.getenv("PROFILE_GH_TOKEN") or ""
    return _request_json(path, token)


def api_graphql(query: str, variables: dict[str, Any], token: str) -> Any:
    return _request_json(
        "/graphql",
        token,
        {"query": query, "variables": variables},
    )


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def fmt_number(value: int) -> str:
    return f"{value:,}"


def truncate(value: str, limit: int) -> str:
    normalized = " ".join(value.split())
    return normalized if len(normalized) <= limit else normalized[: limit - 3].rstrip() + "..."


def format_date(value: Any) -> str:
    parsed = parse_datetime(value)
    if parsed is None:
        return "Date unavailable"
    return parsed.strftime("%Y-%m-%d UTC")


def parse_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def load_featured_projects() -> list[dict[str, Any]]:
    try:
        config = json.loads(PROJECTS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read {PROJECTS_FILE.relative_to(ROOT_DIR)}: {exc}") from exc
    projects = config.get("projects") if isinstance(config, dict) else None
    if not isinstance(projects, list) or not projects:
        raise ValueError("config/featured-projects.json must contain a non-empty projects array")

    validated: list[dict[str, Any]] = []
    for project in projects:
        if not isinstance(project, dict):
            raise ValueError("Each featured project must be a JSON object")
        repository = project.get("repository")
        label = project.get("label")
        if not isinstance(repository, str) or repository.count("/") != 1:
            raise ValueError("Each featured project needs an owner/repository value")
        owner, name = repository.split("/", 1)
        if not owner or not name or any(ch.isspace() for ch in repository):
            raise ValueError(f"Invalid featured repository name: {repository}")
        if owner.casefold() != USERNAME.casefold():
            raise ValueError(f"Featured repository must belong to {USERNAME}: {repository}")
        summary = project.get("summary", "")
        technologies = project.get("technologies", [])
        if not isinstance(summary, str):
            raise ValueError(f"README summary must be a string: {repository}")
        if not isinstance(technologies, list) or any(not isinstance(item, str) or not item for item in technologies):
            raise ValueError(f"Technologies must be a list of non-empty strings: {repository}")
        validated.append(
            {
                "repository": repository,
                "label": label if isinstance(label, str) and label else name,
                "summary": summary,
                "technologies": technologies,
            }
        )
    return validated


def get_repositories() -> list[dict[str, Any]]:
    repositories: list[dict[str, Any]] = []
    page = 1
    while True:
        batch = api_get(
            f"/users/{quote(USERNAME, safe='')}/repos?per_page=100&sort=updated&type=owner&page={page}"
        )
        if not isinstance(batch, list):
            raise GitHubAPIError("GitHub returned an unexpected repository list")
        repositories.extend(
            repo for repo in batch
            if isinstance(repo, dict) and repo.get("private") is not True
        )
        if len(batch) < 100:
            return repositories
        page += 1


def get_repo_languages(full_name: str) -> dict[str, int]:
    path = f"/repos/{quote(full_name, safe='/')}/languages"
    result = api_get(path)
    if not isinstance(result, dict):
        raise GitHubAPIError(f"GitHub returned invalid language data for {full_name}")
    languages: dict[str, int] = {}
    for language, byte_count in result.items():
        if isinstance(byte_count, int) and byte_count >= 0:
            languages[str(language)] = byte_count
        else:
            raise GitHubAPIError(f"GitHub returned invalid language byte counts for {full_name}")
    return languages


def collect_language_bytes(
    repositories: list[dict[str, Any]] | None,
) -> tuple[Counter[str], dict[str, dict[str, int]], bool]:
    totals: Counter[str] = Counter()
    per_repository: dict[str, dict[str, int]] = {}
    if repositories is None:
        return totals, per_repository, False

    complete = True
    for repository in repositories:
        if repository.get("fork") is True:
            continue
        full_name = repository.get("full_name")
        if not isinstance(full_name, str) or not full_name:
            complete = False
            continue
        try:
            languages = get_repo_languages(full_name)
        except GitHubAPIError as exc:
            print(f"Warning: language data unavailable for {full_name}: {exc}", file=sys.stderr)
            complete = False
            if exc.status_code in (403, 429):
                break
            continue
        per_repository[full_name.casefold()] = languages
        totals.update(languages)
    return totals, per_repository, complete


def calculate_contribution_stats(
    days: list[dict[str, Any]],
    today: date | None = None,
    total_contributions: int | None = None,
) -> dict[str, int] | None:
    counts: dict[date, int] = {}
    for item in days:
        if not isinstance(item, dict):
            continue
        try:
            day = date.fromisoformat(str(item.get("date", "")))
            count = int(item.get("contributionCount", -1))
        except (TypeError, ValueError):
            continue
        if count < 0:
            continue
        counts[day] = count
    if not counts:
        return None

    ordered = sorted(counts)
    longest = 0
    run = 0
    previous: date | None = None
    for day in ordered:
        if counts[day] > 0:
            run = run + 1 if previous == day - timedelta(days=1) else 1
            longest = max(longest, run)
        else:
            run = 0
        previous = day

    current_day = today or datetime.now(timezone.utc).date()
    if counts.get(current_day, 0) > 0:
        streak_end = current_day
    elif counts.get(current_day - timedelta(days=1), 0) > 0:
        streak_end = current_day - timedelta(days=1)
    else:
        streak_end = None

    current = 0
    cursor = streak_end
    while cursor is not None and counts.get(cursor, 0) > 0:
        current += 1
        cursor -= timedelta(days=1)

    total = total_contributions if total_contributions is not None else sum(counts.values())
    return {
        "total": max(0, int(total)),
        "current_streak": current,
        "longest_streak": longest,
    }


def get_contribution_stats() -> dict[str, int] | None:
    token = os.getenv("PROFILE_GH_TOKEN", "")
    if not token:
        print("PROFILE_GH_TOKEN is not set; contribution totals and streaks are omitted.")
        return None

    today = datetime.now(timezone.utc).date()
    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          totalContributions
          contributionCalendar {
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
      }
    }
    """
    variables = {
        "login": USERNAME,
        "from": f"{today - timedelta(days=364)}T00:00:00Z",
        "to": f"{today}T23:59:59Z",
    }
    try:
        response = api_graphql(query, variables, token)
    except GitHubAPIError as exc:
        print(f"Warning: contribution data unavailable: {exc}", file=sys.stderr)
        return None

    if not isinstance(response, dict) or response.get("errors"):
        print("Warning: GitHub GraphQL did not return contribution data.", file=sys.stderr)
        return None
    user = (response.get("data") or {}).get("user")
    collection = (user or {}).get("contributionsCollection")
    calendar = (collection or {}).get("contributionCalendar")
    weeks = (calendar or {}).get("weeks")
    if not isinstance(weeks, list):
        print("Warning: GitHub GraphQL did not return a contribution calendar.", file=sys.stderr)
        return None
    days = [
        day
        for week in weeks
        if isinstance(week, dict)
        for day in (week.get("contributionDays") or [])
        if isinstance(day, dict)
    ]
    total = collection.get("totalContributions")
    if not isinstance(total, int) or total < 0:
        print("Warning: GitHub GraphQL returned an invalid contribution total.", file=sys.stderr)
        return None
    return calculate_contribution_stats(days, today=today, total_contributions=total)


def build_profile_dashboard(
    profile: dict[str, Any],
    repositories: list[dict[str, Any]] | None,
    updated_at: datetime,
) -> str:
    metrics: list[tuple[str, str]] = []
    public_repos = profile.get("public_repos")
    followers = profile.get("followers")
    if isinstance(public_repos, int) and public_repos >= 0:
        metrics.append(("PUBLIC REPOSITORIES", fmt_number(public_repos)))
    if repositories is not None:
        metrics.append(("PUBLIC STARS", fmt_number(sum(int(repo.get("stargazers_count") or 0) for repo in repositories))))
    if isinstance(followers, int) and followers >= 0:
        metrics.append(("FOLLOWERS", fmt_number(followers)))
    if repositories is not None:
        metrics.append(("FORKS RECEIVED", fmt_number(sum(int(repo.get("forks_count") or 0) for repo in repositories))))
    columns = 4
    rows = max(1, (len(metrics) + columns - 1) // columns)
    height = 106 + rows * 105 + 36
    cards: list[str] = []
    for index, (label, value) in enumerate(metrics):
        column = index % columns
        row = index // columns
        x = 44 + column * 282
        y = 93 + row * 104
        cards.append(
            f'<rect x="{x}" y="{y}" width="258" height="82" rx="13" fill="{PANEL_ALT}" stroke="{ACCENT}" stroke-opacity=".72"/>'
            f'<text x="{x + 17}" y="{y + 27}" fill="{MUTED}" font-size="11" letter-spacing="1.2">{esc(label)}</text>'
            f'<text x="{x + 17}" y="{y + 61}" fill="{WHITE}" font-size="27" font-weight="700">{esc(value)}</text>'
        )
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 {height}" role="img" aria-labelledby="dashboard-title dashboard-desc">
<title id="dashboard-title">Bhanu Pratap Singh GitHub analytics</title>
<desc id="dashboard-desc">A snapshot of public GitHub repositories, stars, followers and forks.</desc>
<defs><linearGradient id="dashboard-wash" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{BG}"/><stop offset="1" stop-color="{BURGUNDY}"/></linearGradient></defs>
<rect width="1200" height="{height}" rx="18" fill="url(#dashboard-wash)" stroke="{ACCENT}" stroke-opacity=".8"/>
<text x="44" y="38" fill="{PALE}" font-size="11" letter-spacing="3">BHANU.DEV / PUBLIC GITHUB DATA</text>
<text x="44" y="70" fill="{WHITE}" font-size="22" font-weight="700">Developer analytics</text>
<text x="1155" y="38" text-anchor="end" fill="{MUTED}" font-size="10">UPDATED {esc(updated_at.strftime("%Y-%m-%d %H:%M UTC"))}</text>
{''.join(cards)}
<text x="1155" y="{height - 13}" text-anchor="end" fill="{MUTED}" font-size="9">REPOSITORY TOTALS USE PUBLIC REPOSITORY METADATA · CONTRIBUTION DATA IS OPTIONAL</text>
</svg>'''


def build_language_chart(
    language_bytes: Counter[str],
    complete: bool,
    updated_at: datetime,
) -> str:
    rows: list[str] = []
    heading = "LAST COMPLETE LANGUAGE SNAPSHOT" if complete else "LANGUAGE DATA UNAVAILABLE"
    if not complete:
        message = "Complete public language data is unavailable for this refresh."
        rows.append(f'<text x="60" y="176" fill="{MUTED}" font-size="15">{esc(message)}</text>')
        rows.append(f'<text x="60" y="204" fill="{MUTED}" font-size="12">No partial percentages are shown.</text>')
        height = 270
    else:
        total_bytes = sum(language_bytes.values())
        if total_bytes == 0:
            rows.append(f'<text x="60" y="176" fill="{MUTED}" font-size="15">GitHub returned no public language byte counts.</text>')
            height = 270
        else:
            top = language_bytes.most_common(8)
            for index, (language, amount) in enumerate(top):
                y = 142 + index * 31
                percent = amount / total_bytes * 100
                bar_width = 650 * percent / 100
                color = LANGUAGE_COLORS[index % len(LANGUAGE_COLORS)]
                rows.append(
                    f'<text x="58" y="{y}" fill="{WHITE}" font-size="13">{esc(language)}</text>'
                    f'<rect x="260" y="{y - 12}" width="650" height="9" rx="4.5" fill="#3A202B"/>'
                    f'<rect x="260" y="{y - 12}" width="{bar_width:.2f}" height="9" rx="4.5" fill="{color}"/>'
                    f'<text x="930" y="{y}" fill="{PALE}" font-size="12">{percent:.1f}%</text>'
                )
            height = max(270, 160 + len(top) * 31 + 34)

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 {height}" role="img" aria-labelledby="language-title language-desc">
<title id="language-title">GitHub programming language distribution</title>
<desc id="language-desc">Language percentages are based on GitHub language byte counts across Bhanu's public non-fork repositories.</desc>
<rect width="1000" height="{height}" rx="18" fill="{BG}" stroke="{ACCENT}" stroke-opacity=".8"/>
<text x="42" y="42" fill="{PALE}" font-size="11" letter-spacing="3">{heading}</text>
<text x="42" y="78" fill="{WHITE}" font-size="22" font-weight="700">Programming language distribution</text>
<text x="958" y="42" text-anchor="end" fill="{MUTED}" font-size="10">UPDATED {esc(updated_at.strftime("%Y-%m-%d %H:%M UTC"))}</text>
{''.join(rows)}
<text x="958" y="{height - 14}" text-anchor="end" fill="{MUTED}" font-size="9">TOP 8 · PUBLIC NON-FORK REPOSITORIES · SHARES OF TOTAL REPORTED BYTES</text>
</svg>'''


def build_project_cards(
    projects: list[dict[str, Any]],
    metadata: dict[str, dict[str, Any] | None],
    languages_by_repository: dict[str, dict[str, int]],
    updated_at: datetime,
) -> str:
    columns = 2
    card_width = 542
    card_height = 154
    gap_x = 24
    gap_y = 14
    start_x = 44
    start_y = 91
    rows = (len(projects) + columns - 1) // columns
    height = start_y + rows * (card_height + gap_y) + 32
    cards: list[str] = []

    for index, project in enumerate(projects):
        full_name = project["repository"]
        repo = metadata.get(full_name.casefold())
        x = start_x + (index % columns) * (card_width + gap_x)
        y = start_y + (index // columns) * (card_height + gap_y)
        title = project["label"]
        link = f"https://github.com/{full_name}"
        summary = project.get("summary", "")
        configured_technologies = project.get("technologies", [])
        tags = [item for item in configured_technologies if isinstance(item, str) and item]
        if repo is None:
            description = "Repository metadata unavailable."
            summary_line = f"README: {truncate(summary, 70)}" if summary else ""
            language_labels = "TECH: " + " · ".join(tags[:5]) if tags else "TECHNOLOGY DATA UNAVAILABLE"
            stars = "—"
            forks = "—"
            updated = "Date unavailable"
        else:
            raw_description = repo.get("description")
            has_description = isinstance(raw_description, str) and bool(raw_description.strip())
            description = truncate(raw_description, 76) if has_description else "GitHub description not set."
            summary_line = f"README: {truncate(summary, 70)}" if not has_description and summary else ""
            lang_map = languages_by_repository.get(full_name.casefold(), {})
            topics = repo.get("topics")
            topic_labels = [topic for topic in topics if isinstance(topic, str)] if isinstance(topics, list) else []
            language_labels = [
                name for name, _ in sorted(lang_map.items(), key=lambda item: item[1], reverse=True)[:3]
            ]
            primary = repo.get("language")
            if not language_labels and isinstance(primary, str) and primary:
                language_labels = [primary]
            tags.extend(language_labels)
            tags.extend(topic_labels[:3])
            unique_tags = list(dict.fromkeys(tags))
            language_labels = "TECH: " + " · ".join(unique_tags[:5]) if unique_tags else "TECHNOLOGY DATA UNAVAILABLE"
            stars_value = repo.get("stargazers_count")
            forks_value = repo.get("forks_count")
            stars = fmt_number(stars_value) if isinstance(stars_value, int) and stars_value >= 0 else "—"
            forks = fmt_number(forks_value) if isinstance(forks_value, int) and forks_value >= 0 else "—"
            updated = format_date(repo.get("updated_at"))
        cards.append(
            f'<rect x="{x}" y="{y}" width="{card_width}" height="{card_height}" rx="15" fill="{PANEL}" stroke="{ACCENT}" stroke-opacity=".7"/>'
            f'<path d="M{x + 1} {y + 19}Q{x + 1} {y + 1} {x + 19} {y + 1}H{x + card_width - 19}Q{x + card_width - 1} {y + 1} {x + card_width - 1} {y + 19}" fill="none" stroke="{ROSE}" stroke-opacity=".45"/>'
            f'<a href="{esc(link)}"><text x="{x + 20}" y="{y + 31}" fill="{WHITE}" font-size="17" font-weight="700">{esc(title)}</text></a>'
            f'<text x="{x + 20}" y="{y + 56}" fill="{PALE}" font-size="12">{esc(description)}</text>'
            f'<text x="{x + 20}" y="{y + 75}" fill="{MUTED}" font-size="11">{esc(summary_line)}</text>'
            f'<text x="{x + 20}" y="{y + 101}" fill="{ROSE}" font-size="10" letter-spacing=".2">{esc(truncate(language_labels, 84))}</text>'
            f'<text x="{x + 20}" y="{y + 132}" fill="{WHITE}" font-size="11">STARS {esc(stars)}  ·  FORKS {esc(forks)}</text>'
            f'<text x="{x + card_width - 20}" y="{y + 132}" text-anchor="end" fill="{MUTED}" font-size="10">UPDATED {esc(updated)}</text>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 {height}" role="img" aria-labelledby="projects-title projects-desc">
<title id="projects-title">Featured GitHub projects</title>
<desc id="projects-desc">Repository metadata, descriptions, languages, stars, forks and last-updated dates for configured public projects.</desc>
<defs><linearGradient id="projects-wash" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{BG}"/><stop offset="1" stop-color="{BURGUNDY}"/></linearGradient></defs>
<rect width="1200" height="{height}" rx="18" fill="url(#projects-wash)" stroke="{ACCENT}" stroke-opacity=".8"/>
<text x="44" y="39" fill="{PALE}" font-size="11" letter-spacing="3">FEATURED WORK / LIVE REPOSITORY METADATA</text>
<text x="44" y="70" fill="{WHITE}" font-size="22" font-weight="700">Selected projects</text>
<text x="1156" y="39" text-anchor="end" fill="{MUTED}" font-size="10">UPDATED {esc(updated_at.strftime("%Y-%m-%d %H:%M UTC"))}</text>
{''.join(cards)}
<text x="1156" y="{height - 13}" text-anchor="end" fill="{MUTED}" font-size="9">REPOSITORY UPDATED AT DOES NOT ASSERT A CODE CONTRIBUTION</text>
</svg>'''


def _event_details(event: dict[str, Any]) -> tuple[str, str]:
    event_type = event.get("type")
    event_type = event_type if isinstance(event_type, str) else "UnknownEvent"
    payload = event.get("payload")
    payload = payload if isinstance(payload, dict) else {}
    if event_type == "PushEvent":
        commits = payload.get("commits")
        count = len(commits) if isinstance(commits, list) else 0
        return "PUBLIC PUSH EVENT", f"{count} commit{'s' if count != 1 else ''} listed in the event"
    if event_type in ("PullRequestEvent", "IssuesEvent"):
        action = payload.get("action")
        action = action.title() if isinstance(action, str) else "Updated"
        kind = "pull request" if event_type == "PullRequestEvent" else "issue"
        return f"PUBLIC {kind.upper()} EVENT", action
    if event_type == "CreateEvent":
        ref_type = payload.get("ref_type")
        return "PUBLIC CREATE EVENT", f"Created {ref_type}" if isinstance(ref_type, str) else "Created repository resource"
    if event_type == "ReleaseEvent":
        return "PUBLIC RELEASE EVENT", "Release activity reported by GitHub"
    label = event_type.removesuffix("Event").replace("_", " ")
    return "PUBLIC EVENT", label or "Activity reported by GitHub"


def build_activity(
    events: list[dict[str, Any]] | None,
    repositories: list[dict[str, Any]] | None,
    updated_at: datetime,
) -> str:
    entries: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    if events is not None:
        seen_event_ids: set[str] = set()
        for event in events:
            if not isinstance(event, dict):
                continue
            event_id = event.get("id")
            if isinstance(event_id, str) and event_id in seen_event_ids:
                continue
            if isinstance(event_id, str):
                seen_event_ids.add(event_id)
            repo = event.get("repo")
            full_name = repo.get("name") if isinstance(repo, dict) else None
            timestamp = parse_datetime(event.get("created_at"))
            if not isinstance(full_name, str) or timestamp is None:
                continue
            kind, detail = _event_details(event)
            key = (kind, full_name, timestamp.isoformat())
            if key in seen:
                continue
            seen.add(key)
            entries.append(
                {
                    "kind": kind,
                    "detail": detail,
                    "repository": full_name,
                    "timestamp": timestamp,
                }
            )

    if repositories is not None:
        recent_repositories = sorted(
            (
                repo for repo in repositories
                if repo.get("fork") is not True and isinstance(repo.get("updated_at"), str)
            ),
            key=lambda repo: repo.get("updated_at", ""),
            reverse=True,
        )
        for repo in recent_repositories[:3]:
            full_name = repo.get("full_name")
            timestamp = parse_datetime(repo.get("updated_at"))
            if not isinstance(full_name, str) or timestamp is None:
                continue
            kind = "REPOSITORY METADATA UPDATE"
            key = (kind, full_name, timestamp.isoformat())
            if key in seen:
                continue
            seen.add(key)
            entries.append(
                {
                    "kind": kind,
                    "detail": "Updated timestamp; not proof of a code contribution",
                    "repository": full_name,
                    "timestamp": timestamp,
                }
            )

    entries.sort(key=lambda item: item["timestamp"], reverse=True)
    entries = entries[:5]
    height = max(235, 113 + len(entries) * 57 + 36)
    rows: list[str] = []
    for index, item in enumerate(entries):
        y = 117 + index * 57
        repository = item["repository"]
        link = f"https://github.com/{repository}"
        when = item["timestamp"].strftime("%d %b %Y · %H:%M UTC")
        rows.append(
            f'<circle cx="55" cy="{y - 4}" r="4" fill="{ROSE}"/>'
            f'<text x="76" y="{y - 9}" fill="{ROSE}" font-size="9" letter-spacing="1.1">{esc(item["kind"])}</text>'
            f'<text x="76" y="{y + 12}" fill="{WHITE}" font-size="13">{esc(truncate(item["detail"], 66))}</text>'
            f'<a href="{esc(link)}"><text x="76" y="{y + 31}" fill="{PALE}" font-size="11">{esc(truncate(repository, 70))}</text></a>'
            f'<text x="1147" y="{y - 5}" text-anchor="end" fill="{MUTED}" font-size="10">{esc(when)}</text>'
        )
    if not rows:
        reason = "No recent public events or repository updates were returned." if events is not None or repositories is not None else "Recent public activity data is unavailable for this refresh."
        rows.append(f'<text x="55" y="128" fill="{MUTED}" font-size="14">{esc(reason)}</text>')

    footer = (
        "PUBLIC EVENTS UNAVAILABLE THIS REFRESH · METADATA UPDATES ARE NOT CONTRIBUTION CLAIMS"
        if events is None
        else "PUBLIC EVENTS ARE LIMITED BY GITHUB · METADATA UPDATES ARE NOT CONTRIBUTION CLAIMS"
    )
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 {height}" role="img" aria-labelledby="activity-title activity-desc">
<title id="activity-title">Recent public GitHub activity</title>
<desc id="activity-desc">Public GitHub events are distinguished from repository metadata update timestamps, which do not imply code contributions.</desc>
<rect width="1200" height="{height}" rx="18" fill="{BG}" stroke="{ACCENT}" stroke-opacity=".8"/>
<text x="45" y="39" fill="{PALE}" font-size="11" letter-spacing="3">ACTIVITY STREAM / PUBLIC DATA</text>
<text x="45" y="71" fill="{WHITE}" font-size="22" font-weight="700">Recent activity</text>
<text x="1150" y="39" text-anchor="end" fill="{MUTED}" font-size="10">UPDATED {esc(updated_at.strftime("%Y-%m-%d %H:%M UTC"))}</text>
<path d="M55 103V{height - 28}" stroke="{BURGUNDY}" stroke-width="2"/>
{''.join(rows)}
<text x="1150" y="{height - 13}" text-anchor="end" fill="{MUTED}" font-size="9">{esc(footer)}</text>
</svg>'''


def build_streak_svg(
    contributions: dict[str, int] | None,
    updated_at: datetime,
    token_configured: bool,
) -> str:
    if contributions is None:
        message = (
            "GraphQL contribution data is unavailable; verify token access or API status."
            if token_configured
            else "Set optional PROFILE_GH_TOKEN with read:user access to enable GraphQL data."
        )
        content = (
            f'<text x="45" y="144" fill="{WHITE}" font-size="17">Contribution metrics are not available.</text>'
            f'<text x="45" y="176" fill="{MUTED}" font-size="12">{esc(message)}</text>'
        )
    else:
        values = [
            ("CONTRIBUTIONS · 365 DAYS", contributions["total"]),
            ("CURRENT STREAK · DAYS", contributions["current_streak"]),
            ("LONGEST STREAK · DAYS", contributions["longest_streak"]),
        ]
        content = "".join(
            f'<g><rect x="{45 + index * 375}" y="108" width="345" height="82" rx="13" fill="{PANEL_ALT}" stroke="{ACCENT}" stroke-opacity=".72"/>'
            f'<text x="{62 + index * 375}" y="137" fill="{MUTED}" font-size="10" letter-spacing="1">{esc(label)}</text>'
            f'<text x="{62 + index * 375}" y="171" fill="{WHITE}" font-size="26" font-weight="700">{fmt_number(value)}</text></g>'
            for index, (label, value) in enumerate(values)
        )
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 225" role="img" aria-labelledby="streak-title streak-desc">
<title id="streak-title">GitHub contribution-calendar statistics</title>
<desc id="streak-desc">Total contributions and contribution streaks from GitHub GraphQL when optional authenticated data is available.</desc>
<rect width="1200" height="225" rx="18" fill="{BG}" stroke="{ACCENT}" stroke-opacity=".8"/>
<text x="45" y="41" fill="{PALE}" font-size="11" letter-spacing="3">CONTRIBUTION CALENDAR / GRAPHQL</text>
<text x="45" y="76" fill="{WHITE}" font-size="22" font-weight="700">Contribution statistics</text>
<text x="1150" y="41" text-anchor="end" fill="{MUTED}" font-size="10">UPDATED {esc(updated_at.strftime("%Y-%m-%d %H:%M UTC"))}</text>
{content}
<text x="1150" y="211" text-anchor="end" fill="{MUTED}" font-size="9">AS REPORTED BY GITHUB'S CONTRIBUTION CALENDAR</text>
</svg>'''


def fetch_project_metadata(
    projects: list[dict[str, str]],
    repositories: list[dict[str, Any]] | None,
) -> dict[str, dict[str, Any] | None]:
    index = {
        repo["full_name"].casefold(): repo
        for repo in repositories or []
        if isinstance(repo.get("full_name"), str)
    }
    metadata: dict[str, dict[str, Any] | None] = {}
    for project in projects:
        full_name = project["repository"]
        repo = index.get(full_name.casefold())
        if repo is None:
            try:
                result = api_get(f"/repos/{quote(full_name, safe='/')}")
                repo = result if isinstance(result, dict) and result.get("private") is not True else None
            except GitHubAPIError as exc:
                print(f"Warning: featured repository metadata unavailable for {full_name}: {exc}", file=sys.stderr)
        metadata[full_name.casefold()] = repo
    return metadata


def write_if_changed(path: Path, content: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    old = path.read_text(encoding="utf-8") if path.exists() else None
    if old == content:
        print(f"Unchanged: {path.relative_to(ROOT_DIR)}")
        return False
    temporary = path.with_suffix(path.suffix + ".tmp")
    try:
        temporary.write_text(content, encoding="utf-8", newline="\n")
        temporary.replace(path)
    finally:
        if temporary.exists():
            temporary.unlink()
    print(f"Updated: {path.relative_to(ROOT_DIR)}")
    return True


def main() -> int:
    try:
        projects = load_featured_projects()
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    try:
        profile = api_get(f"/users/{quote(USERNAME, safe='')}")
    except GitHubAPIError as exc:
        print(f"ERROR: profile data unavailable; generated assets were left unchanged: {exc}", file=sys.stderr)
        return 1
    if not isinstance(profile, dict):
        print("ERROR: GitHub returned an unexpected profile response; assets were left unchanged.", file=sys.stderr)
        return 1

    repositories: list[dict[str, Any]] | None
    try:
        repositories = get_repositories()
    except GitHubAPIError as exc:
        print(f"Warning: public repository list unavailable; repository totals are omitted: {exc}", file=sys.stderr)
        repositories = None

    language_bytes, languages_by_repository, languages_complete = collect_language_bytes(repositories)
    project_metadata = fetch_project_metadata(projects, repositories)
    if languages_complete:
        for project in projects:
            full_name = project["repository"]
            repo = project_metadata.get(full_name.casefold())
            if repo is None:
                continue
            key = full_name.casefold()
            if key in languages_by_repository:
                continue
            try:
                languages_by_repository[key] = get_repo_languages(full_name)
            except GitHubAPIError as exc:
                print(f"Warning: project language data unavailable for {full_name}: {exc}", file=sys.stderr)

    try:
        events_response = api_get(f"/users/{quote(USERNAME, safe='')}/events/public?per_page=30")
        events = events_response if isinstance(events_response, list) else None
        if events is None:
            print("Warning: GitHub returned an unexpected public events response.", file=sys.stderr)
    except GitHubAPIError as exc:
        print(f"Warning: public activity unavailable for this refresh: {exc}", file=sys.stderr)
        events = None

    contributions = get_contribution_stats()
    updated_at = datetime.now(timezone.utc)
    assets = {
        OUTPUT_DIR / "profile-dashboard.svg": build_profile_dashboard(
            profile,
            repositories,
            updated_at,
        ),
        OUTPUT_DIR / "project-cards.svg": build_project_cards(
            projects,
            project_metadata,
            languages_by_repository,
            updated_at,
        ),
        OUTPUT_DIR / "recent-activity.svg": build_activity(
            events,
            repositories,
            updated_at,
        ),
        OUTPUT_DIR / "streak.svg": build_streak_svg(
            contributions,
            updated_at,
            token_configured=bool(os.getenv("PROFILE_GH_TOKEN")),
        ),
    }
    language_path = OUTPUT_DIR / "language-stats.svg"
    if languages_complete or not language_path.exists():
        assets[language_path] = build_language_chart(
            language_bytes,
            languages_complete,
            updated_at,
        )
    else:
        print("Language data was incomplete; preserving the last complete language snapshot.")
    for path, content in assets.items():
        write_if_changed(path, content)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
