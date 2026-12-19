# pr-pulse

[![CI](https://github.com/c-tonneslan/pr-pulse/actions/workflows/ci.yml/badge.svg)](https://github.com/c-tonneslan/pr-pulse/actions/workflows/ci.yml)

What actually predicts whether a pull request gets merged?

I pulled the last 200 closed PRs from 24 large open source repos across Go, Rust, TypeScript, Python, and C/C++ (4,750 PRs total), loaded them into DuckDB, and looked at what correlates with merge rate. Findings below; code is in [`scripts/`](scripts/).

This isn't a paper. I'm a software engineer who likes data, not a statistician, and 24 repos isn't a universe. Treat it as a portrait of one slice of OSS, not a universal truth.

## TL;DR

- **PR size barely matters until it's huge.** Merge rates hover around 61-69% from 1-line PRs all the way through 1,000-line PRs. The cliff starts at 1,000+, and 10k+ PRs merge at only 20%.
- **Author association is the dominant signal.** Org members merge at 87%. Contributors who've landed something before merge at 69%. People GitHub has never seen on this repo merge at **2%**. That's the entire signal, sitting on top of everything else.
- **Time-to-merge tracks language community more than repo size.** TypeScript repos in this sample have a median time to merge of 4.7 hours. C repos are 70.8 hours. That's a 15x spread.
- **Day of week looks boring, which is itself a finding.** Merge rate across weekdays varies by only a few points. "Don't ship on Friday" doesn't really apply to OSS, probably because reviewers aren't sitting there waiting.
- **One review is enough.** PRs with zero formal reviews merge at 29%. PRs with one merge at 84%. After that it's basically flat. The cliff is at "did anyone look", not "how many people looked."

## The dataset

4,750 PRs from these repos (last ~200 closed each, all opened between Feb 2024 and May 2026):

| Language | Repos |
|---|---|
| Go | gin-gonic/gin, kubernetes, etcd-io/etcd, nats-io/nats.go, prometheus, gohugoio/hugo |
| Rust | rust-analyzer, tokio-rs/tokio, BurntSushi/ripgrep, alacritty, sharkdp/bat |
| TypeScript | vercel/next.js, microsoft/vscode, sveltejs/svelte, vitejs/vite, denoland/deno |
| Python | django, fastapi, psf/requests, pandas-dev/pandas, scikit-learn |
| C / C++ | bitcoin, redis, openssl |

Fetched with the GitHub GraphQL API (one request per 50 PRs), so the whole crawl runs in about a minute and stays well under the 5000/hour rate limit. Raw JSON goes to `data/raw/*.jsonl`, the cleaned table is `data/prs.parquet`, and DuckDB does the analysis. See [`scripts/fetch.py`](scripts/fetch.py) and [`scripts/analyze.py`](scripts/analyze.py).

## Findings

### 1. Author association is the entire signal

![author association](docs/charts/author_association.png)

The merge rate by `authorAssociation` (GitHub's classification of how the PR opener relates to the repo):

| Association | n | Merge rate |
|---|---:|---:|
| COLLABORATOR | 258 | 91.9% |
| MEMBER | 1,581 | 87.4% |
| CONTRIBUTOR (has a prior merge here) | 1,968 | 69.0% |
| NONE (no prior relationship) | 920 | **2.1%** |

These four rows add up to 4,727, not 4,750. `analyze.py` only prints association buckets with at least 50 PRs (`HAVING n >= 50`), so the other 23 PRs sit in rarer GitHub values that fell under that cutoff. They aren't `FIRST_TIME_CONTRIBUTOR` (that bar is empty in the chart) or null (nulls are folded into `NONE`), so they're some mix of `OWNER`, `FIRST_TIMER` and `MANNEQUIN`. The raw data isn't committed, so the exact split isn't recorded here.

That 2% on `NONE` is the most striking number in the dataset. It's saying: the second GitHub flags you as a stranger to a repo, your PR is essentially dead on arrival. The merge rate is so close to zero that I went back and double-checked the parsing.

What's actually in that 920-PR bucket? A mix of:
- One-off contributors who fix a typo and never come back. Often these get auto-closed after a stale-bot bumps them, or get superseded by a maintainer making the same fix themselves.
- Bots and obvious spam (`@bot` accounts that aren't whitelisted).
- PRs from contributors who have submitted to other repos in the org but not this one (`NONE` is per-repo).
- Drive-by feature requests that maintainers close without engaging.

The first three buckets account for almost all of it. The takeaway isn't "first-time contributors are unwelcome", it's "drive-by PRs without an issue or a maintainer ping rarely land, and most of them aren't actually trying to."

### 2. PR size barely matters until it's enormous

![merge rate by size](docs/charts/merge_rate_by_size.png)

| Size (lines changed) | n | Merge rate |
|---|---:|---:|
| 1-10 | 1,433 | 61.3% |
| 11-50 | 1,419 | 63.6% |
| 51-200 | 1,143 | 65.7% |
| 201-1,000 | 584 | 69.0% |
| 1k-10k | 146 | 54.1% |
| 10k+ | 25 | 20.0% |

This was the surprise. The "small PRs always win" folk wisdom doesn't show up here. From 1 line to 1,000 lines, the merge rate climbs slightly. Mid-sized PRs (200-1,000 lines) actually have the highest merge rate at 69%. It's only at 1,000+ that the curve drops, and at 10k+ it collapses.

My guess at the mechanism: tiny PRs include a lot of low-effort drive-bys (see point 1) that drag the average down. Mid-sized PRs are usually substantive features by real contributors with maintainer alignment. 10k+ PRs are dump-the-entire-rewrite affairs that nobody wants to review.

So the advice isn't "keep your PR small" so much as "keep it scoped to something a reviewer can hold in their head," which usually but not always means small.

### 3. Time to merge tracks the language ecosystem

![time to merge by language](docs/charts/time_to_merge_by_language.png)

Median hours to merge:

| Language | Median | p90 |
|---|---:|---:|
| TypeScript | 4.7h | 90h |
| Rust | 12.4h | 220h |
| Python | 17.0h | 180h |
| Go | 20.9h | 291h |
| C++ | 48.0h | 486h |
| C | 70.8h | 433h |

TypeScript repos in this sample (Next.js, VSCode, Svelte, Vite, Deno) merge PRs in median 4.7 hours. C repos (Bitcoin, Redis, OpenSSL) take 70.8. That's a 15x spread.

I expected the biggest repos (Kubernetes, VSCode) to be the slowest, and they're at the high end of their respective languages, but the language signal is much stronger than the size signal. My read: it's about how many paid full-time maintainers each ecosystem has. Vercel and Microsoft have multiple full-time devs on review rotation. Bitcoin Core does not. The Redis review process is also notoriously rigorous in a way that adds days even to small changes.

### 4. Day of week is mostly noise

![day of week](docs/charts/dow_pattern.png)

Merge rate across weekdays varies by only a few percentage points. Saturday and Sunday dip noticeably, but they have fewer PRs to begin with. The "don't ship on Friday" advice is real for production code but not for OSS PRs, where the review timeline is decoupled from the opener's workday.

The volume signal is more interesting than the merge-rate signal: PR volume drops by about 60% from Wednesday to Sunday.

### 5. The review cliff is at zero, not at five

![reviews vs merges](docs/charts/review_count.png)

PRs with zero formal reviews merge at 29%. PRs with one review merge at 84%. The merge rate barely moves after that: 2-3 reviews 82%, 4-5 reviews 79%, 11+ reviews 79%. I expected to find a "too many reviews means controversy" effect with a clearer dip on the right side; the data doesn't really back it up. The decisive variable is whether anyone bothered to formally review at all.

(The 0-review bucket is huge, n=1,656. Those are mostly merged-without-review by maintainers on their own repos and stale PRs that were closed unmerged. The split inside that bucket is roughly 29% / 71% merged vs not, which means even the "I'll merge my own one-liner" cases get outweighed by the drive-bys.)

## Caveats

- **24 repos isn't a universe.** Different ecosystems have different cultures. Bitcoin's review process is on a different planet from Vite's. I tried to pick a mix.
- **`authorAssociation` is per-repo.** A "non-member" of `tokio-rs/tokio` might be a long-time maintainer of three other major Rust crates. The category captures permissions, not expertise.
- **`authorAssociation` is a current snapshot, not the status at PR time.** The API returns the author's relationship to the repo as of the crawl. Once a first-time contributor's PR is merged they have a commit in the repo, so that PR (and their earlier ones) comes back labeled `CONTRIBUTOR`. First-timers whose PR succeeded get moved out of `NONE`/`FIRST_TIME_CONTRIBUTOR`, which leaves mostly the unmerged ones behind. That biases the first-timer merge rate downward (the 2.1% above is a floor, not a fair estimate) and nudges `CONTRIBUTOR` up.
- **Closed-not-merged includes spam.** Some projects close stale-but-valid PRs; others close obvious junk. Both are "not merged" but they're different signals. The `NONE` bucket is probably mostly the latter.
- **All timestamps are UTC.** The day-of-week chart would look different sliced per the contributor's local time, which I didn't try to recover.
- **Recent only.** Last 200 closed PRs per repo, so older patterns don't show up. Useful for "current state of OSS" but not for trends over time.

## Reproducing

```bash
git clone https://github.com/c-tonneslan/pr-pulse
cd pr-pulse
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
gh auth status                # the script reads the token via `gh auth token`
python scripts/fetch.py       # writes data/raw/*.jsonl  (~1 min, ~8MB)
python scripts/analyze.py     # writes data/prs.parquet and docs/charts/*.png
```

To point it at different repos, edit `REPOS` at the top of `scripts/fetch.py`.

## Stack

DuckDB + Pandas + Matplotlib + the GitHub GraphQL API. No frameworks, no notebooks, just scripts you can run end-to-end in under two minutes from a fresh clone.

MIT. Built by [Charlie Tonneslan](https://c-tonneslan-portfolio.vercel.app/).
