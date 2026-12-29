#!/usr/bin/env python3
"""Add today's public download counts to a history file, for `site/stats.html`.

GitHub shows running totals and keeps no history of them, so a number not written down on the day is
gone. `.github/workflows/collect-stats.yml` runs this daily and commits the file to the `stats`
branch, which holds nothing else (the shape the `appcast` branch already uses), so a day's numbers
are not a commit on `main` or a deploy of the site.

Everything here is already public on GitHub. Nothing comes from anyone's server: Familiar sends no
telemetry, and `privacy.html` says so.

    python3 site/scripts/collect-stats.py stats.json
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = "seethroughlab/familiar"
API = f"https://api.github.com/repos/{REPO}"
PACKAGE_PAGE = f"https://github.com/{REPO}/pkgs/container/familiar"


def fetch(url: str) -> str:
    headers = {"User-Agent": "familiar-stats"}
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = f"Bearer {token}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
        return r.read().decode("utf-8")


def fetch_releases() -> list[dict]:
    releases: list[dict] = []
    page = 1
    while batch := json.loads(fetch(f"{API}/releases?per_page=100&page={page}")):
        releases += batch
        page += 1
    return releases


def summarise_releases(releases: list[dict]) -> list[dict]:
    """Mac downloads per release, newest first.

    The same disk image is published under two names. `Familiar-Server-<version>.dmg` is what the
    app's updater fetches (`appcast.py`); the plain `Familiar-Server.dmg` is what the site links
    (ADR-0148), so the first is mostly updates and the second mostly new installs. Until the end of
    2026 the site named the versioned file, so older counts mix the two.

    `model` counts the analysis model, which a server outside Docker fetches once, on its first start
    (`clap_artifacts.py`), so it is the nearest thing to "new servers set up". The image carries its own.
    """
    out = []
    for release in releases:
        counts = {a["name"]: a["download_count"] for a in release["assets"]}
        versioned = sum(n for name, n in counts.items() if re.fullmatch(r"Familiar-Server-.+\.dmg", name))
        if not any(name.endswith(".dmg") for name in counts):
            continue
        out.append({
            "tag": release["tag_name"],
            "published": release["published_at"][:10],
            "mac_direct": counts.get("Familiar-Server.dmg", 0),
            "mac_versioned": versioned,
            "model": counts.get("clap_text.onnx", 0),
        })
    return sorted(out, key=lambda r: (r["published"], r["tag"]), reverse=True)


def parse_docker_pulls(html: str) -> int | None:
    """The package page's total. GitHub's API has no pull count, so this reads the page."""
    m = re.search(r'Total downloads</span>\s*<h3 title="(\d+)"', html)
    return int(m.group(1)) if m else None


def add_day(history: dict, day: dict, releases: list[dict]) -> dict:
    """Replace the day if it is already there, so a second run the same day corrects the first."""
    days = [d for d in history.get("days", []) if d["date"] != day["date"]]
    return {"days": sorted([*days, day], key=lambda d: d["date"]), "releases": releases}


def main() -> int:
    path = Path(sys.argv[1])
    history = json.loads(path.read_text()) if path.exists() else {}

    releases = summarise_releases(fetch_releases())
    repo = json.loads(fetch(API))
    try:
        docker = parse_docker_pulls(fetch(PACKAGE_PAGE))
    except OSError as exc:
        print(f"package page: {exc}", file=sys.stderr)
        docker = None

    day = {
        "date": datetime.now(timezone.utc).date().isoformat(),
        "mac_direct": sum(r["mac_direct"] for r in releases),
        "mac_versioned": sum(r["mac_versioned"] for r in releases),
        "model": sum(r["model"] for r in releases),
        "docker": docker,
        "stars": repo["stargazers_count"],
        "forks": repo["forks_count"],
    }
    path.write_text(json.dumps(add_day(history, day, releases), indent=1) + "\n")
    print(json.dumps(day))
    if docker is None:
        # The rest of the day is saved first; the workflow commits it and then goes red.
        print("no Docker count: GitHub's package page changed or did not answer", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
