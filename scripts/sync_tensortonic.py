#!/usr/bin/env python3
"""Sync TensorTonic solution commits into the Nekko Labs activity heatmap.

The TensorTonic Solutions repository is public and its generated commit messages
use the form "Solve <problem-slug>". Commit dates are used as the activity date.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

REPOSITORY = os.getenv("TENSORTONIC_REPO", "nekkok1/TensorTonic-Solutions")
TOKEN = os.getenv("GITHUB_TOKEN", "")
API = "https://api.github.com"


def get_json(url: str):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "nekko-labs-heatmap-sync",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def read_problem_titles() -> dict[str, tuple[str, str]]:
    """Read exact display titles and URLs from the generated README index."""
    url = f"https://raw.githubusercontent.com/{REPOSITORY}/main/README.md"
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "nekko-labs-heatmap-sync"})
        with urllib.request.urlopen(request, timeout=30) as response:
            readme = response.read().decode("utf-8")
    except (OSError, urllib.error.URLError):
        return {}

    titles: dict[str, tuple[str, str]] = {}
    for line in readme.splitlines():
        if "tensortonic.com/problems/" not in line or line.lstrip().startswith("|---"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 3:
            continue
        match = re.search(r"https://www\.tensortonic\.com/problems/([^/?#|)]+)", cells[2])
        if match:
            titles[match.group(1)] = (cells[0], f"https://www.tensortonic.com/problems/{match.group(1)}")
    return titles


def fallback_title(slug: str) -> str:
    title = slug.replace("-", " ").title()
    for old, new in {
        "Relu": "ReLU",
        "Numpy": "NumPy",
        "Sql": "SQL",
        "Cuda": "CUDA",
        "Gpu": "GPU",
        "Ml": "ML",
        "Llm": "LLM",
    }.items():
        title = title.replace(old, new)
    return title


def collect_solves() -> list[dict[str, str]]:
    """Collect one activity record per problem per calendar day.

    A problem may be solved again on a later day. Keep those later activity
    dates so the heatmap and streak calculation do not lose them, while the
    frontend counts unique problem slugs for the lifetime solved total.
    """
    titles = read_problem_titles()
    by_slug_and_date: dict[tuple[str, str], dict[str, str]] = {}
    page = 1

    while True:
        url = f"{API}/repos/{REPOSITORY}/commits?per_page=100&page={page}"
        commits = get_json(url)
        if not commits:
            break

        for item in commits:
            message = (item.get("commit", {}).get("message") or "").splitlines()[0].strip()
            match = re.fullmatch(r"Solve\\s+([a-z0-9][a-z0-9-]*)", message, flags=re.IGNORECASE)
            if not match:
                continue

            slug = match.group(1).lower()
            date_text = (
                item.get("commit", {}).get("author", {}).get("date")
                or item.get("commit", {}).get("committer", {}).get("date")
            )
            if not date_text:
                continue
            activity_date = datetime.fromisoformat(date_text.replace("Z", "+00:00")).date().isoformat()
            title, problem_url = titles.get(
                slug,
                (fallback_title(slug), f"https://www.tensortonic.com/problems/{slug}"),
            )
            record = {
                "date": activity_date,
                "platform": "TensorTonic",
                "slug": slug,
                "title": title,
                "topic": "other",
                "url": problem_url,
            }

            # Ignore duplicate commits for the same problem on the same day,
            # but preserve a later solve of that problem on a different day.
            by_slug_and_date[(slug, activity_date)] = record

        if len(commits) < 100:
            break
        page += 1

    return sorted(
        by_slug_and_date.values(),
        key=lambda row: (row["date"], row["title"].lower(), row["slug"]),
    )

def main() -> None:
    solves = collect_solves()
    output = {"solves": solves}
    destination = Path("data/daily-practice.json")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {len(solves)} TensorTonic solves to {destination}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"TensorTonic heatmap sync failed: {exc}", file=sys.stderr)
        raise
