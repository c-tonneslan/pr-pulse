"""Fetch PR data from a curated list of OSS repos via the GitHub GraphQL API.

Stores one JSONL file per repo under data/raw/. Each line is one PR. Re-runs
are cheap: existing files are skipped unless --force is passed.

Auth comes from `gh auth token`; install and log in to the gh CLI before
running.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Iterator

import requests

REPOS = [
    # Go
    ("gin-gonic", "gin"),
    ("kubernetes", "kubernetes"),
    ("etcd-io", "etcd"),
    ("nats-io", "nats.go"),
    ("prometheus", "prometheus"),
    ("gohugoio", "hugo"),
    # Rust
    ("rust-lang", "rust-analyzer"),
    ("tokio-rs", "tokio"),
    ("BurntSushi", "ripgrep"),
    ("alacritty", "alacritty"),
    ("sharkdp", "bat"),
    # TypeScript / JavaScript
    ("vercel", "next.js"),
    ("microsoft", "vscode"),
    ("sveltejs", "svelte"),
    ("vitejs", "vite"),
    ("denoland", "deno"),
    # Python
    ("django", "django"),
    ("fastapi", "fastapi"),
    ("psf", "requests"),
    ("pandas-dev", "pandas"),
    ("scikit-learn", "scikit-learn"),
    # C / C++
    ("bitcoin", "bitcoin"),
    ("redis", "redis"),
    ("openssl", "openssl"),
]

REPO_LANGUAGE = {
    ("gin-gonic", "gin"): "Go",
    ("kubernetes", "kubernetes"): "Go",
    ("etcd-io", "etcd"): "Go",
    ("nats-io", "nats.go"): "Go",
    ("prometheus", "prometheus"): "Go",
    ("gohugoio", "hugo"): "Go",
    ("rust-lang", "rust-analyzer"): "Rust",
    ("tokio-rs", "tokio"): "Rust",
    ("BurntSushi", "ripgrep"): "Rust",
    ("alacritty", "alacritty"): "Rust",
    ("sharkdp", "bat"): "Rust",
    ("vercel", "next.js"): "TypeScript",
    ("microsoft", "vscode"): "TypeScript",
    ("sveltejs", "svelte"): "TypeScript",
    ("vitejs", "vite"): "TypeScript",
    ("denoland", "deno"): "TypeScript",
    ("django", "django"): "Python",
    ("fastapi", "fastapi"): "Python",
    ("psf", "requests"): "Python",
    ("pandas-dev", "pandas"): "Python",
    ("scikit-learn", "scikit-learn"): "Python",
    ("bitcoin", "bitcoin"): "C++",
    ("redis", "redis"): "C",
    ("openssl", "openssl"): "C",
}

QUERY = """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequests(states: [MERGED, CLOSED], first: 50, after: $cursor, orderBy: {field: CREATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number
        title
        bodyText
        author { login __typename }
        authorAssociation
        createdAt
        closedAt
        mergedAt
        isDraft
        additions
        deletions
        changedFiles
        commits { totalCount }
        comments { totalCount }
        reviews(first: 50) {
          totalCount
          nodes { author { login } submittedAt state }
        }
      }
    }
  }
}
"""


def gh_token() -> str:
    """Pull a GitHub token from the gh CLI. Lets the script piggyback on
    whatever auth the user already has set up."""
    try:
        out = subprocess.run(
            ["gh", "auth", "token"], capture_output=True, text=True, check=True
        )
        return out.stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        print("error: couldn't read token from `gh auth token`:", e, file=sys.stderr)
        sys.exit(1)


def fetch_repo_prs(
    owner: str, name: str, token: str, max_pages: int
) -> Iterator[dict[str, Any]]:
    """Yield raw PR nodes for one repo, walking up to max_pages pages."""
    cursor = None
    session = requests.Session()
    session.headers.update(
        {
            "Authorization": f"bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "pr-pulse/0.1",
        }
    )

    for _ in range(max_pages):
        resp = session.post(
            "https://api.github.com/graphql",
            json={"query": QUERY, "variables": {"owner": owner, "name": name, "cursor": cursor}},
            timeout=30,
        )
        if resp.status_code == 502:
            time.sleep(2)
            continue
        resp.raise_for_status()
        body = resp.json()
        if "errors" in body:
            # Some repos rate-limit aggressively; bail early.
            print(f"  graphql errors for {owner}/{name}: {body['errors']}", file=sys.stderr)
            return
        repo = body["data"]["repository"]
        if repo is None:
            print(f"  repo {owner}/{name} not found", file=sys.stderr)
            return
        prs = repo["pullRequests"]
        for node in prs["nodes"]:
            yield node
        if not prs["pageInfo"]["hasNextPage"]:
            return
        cursor = prs["pageInfo"]["endCursor"]
        # be a polite client
        time.sleep(0.25)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", default="data/raw", help="Output directory")
    p.add_argument("--pages", type=int, default=4, help="Max pages per repo (50 PRs each)")
    p.add_argument("--force", action="store_true", help="Re-fetch even if cached")
    args = p.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    token = gh_token()

    for owner, name in REPOS:
        slug = f"{owner}__{name}.jsonl"
        path = out / slug
        if path.exists() and not args.force:
            count = sum(1 for _ in path.open())
            print(f"skip {owner}/{name} ({count} cached PRs)")
            continue
        print(f"fetch {owner}/{name} ...", flush=True)
        rows: list[dict[str, Any]] = []
        for node in fetch_repo_prs(owner, name, token, args.pages):
            node["_repo_owner"] = owner
            node["_repo_name"] = name
            node["_repo_language"] = REPO_LANGUAGE.get((owner, name), "Other")
            rows.append(node)
        with path.open("w") as f:
            for row in rows:
                f.write(json.dumps(row) + "\n")
        print(f"  saved {len(rows)} PRs to {path}")


if __name__ == "__main__":
    main()
