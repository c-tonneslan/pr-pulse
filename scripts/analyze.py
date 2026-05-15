"""Crunch the raw PR JSONL files into a Parquet table and generate the
charts that appear in the README. Run after fetch.py.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb
import matplotlib.pyplot as plt
import pandas as pd

CHARTS_DIR = Path("docs/charts")


def load_raw(raw_dir: Path) -> pd.DataFrame:
    """Read every JSONL file and flatten to a tidy DataFrame."""
    rows: list[dict] = []
    for path in sorted(raw_dir.glob("*.jsonl")):
        with path.open() as f:
            for line in f:
                node = json.loads(line)
                if node is None:
                    continue
                author = node.get("author") or {}
                rows.append(
                    {
                        "repo": f"{node['_repo_owner']}/{node['_repo_name']}",
                        "language": node["_repo_language"],
                        "number": node["number"],
                        "title": node["title"],
                        "body_len": len(node.get("bodyText") or ""),
                        "author": author.get("login"),
                        "author_type": author.get("__typename"),
                        "author_association": node.get("authorAssociation"),
                        "created_at": node["createdAt"],
                        "closed_at": node.get("closedAt"),
                        "merged_at": node.get("mergedAt"),
                        "is_draft": bool(node.get("isDraft")),
                        "additions": node["additions"],
                        "deletions": node["deletions"],
                        "changed_files": node["changedFiles"],
                        "commit_count": (node.get("commits") or {}).get("totalCount", 0),
                        "comment_count": (node.get("comments") or {}).get("totalCount", 0),
                        "review_count": (node.get("reviews") or {}).get("totalCount", 0),
                    }
                )
    df = pd.DataFrame(rows)
    df["created_at"] = pd.to_datetime(df["created_at"], utc=True)
    df["closed_at"] = pd.to_datetime(df["closed_at"], utc=True)
    df["merged_at"] = pd.to_datetime(df["merged_at"], utc=True)
    df["merged"] = df["merged_at"].notna()
    df["churn"] = df["additions"] + df["deletions"]
    df["time_to_close_h"] = (df["closed_at"] - df["created_at"]).dt.total_seconds() / 3600.0
    df["time_to_merge_h"] = (df["merged_at"] - df["created_at"]).dt.total_seconds() / 3600.0
    df["day_of_week"] = df["created_at"].dt.day_name()
    df["hour_utc"] = df["created_at"].dt.hour
    return df


def setup_style() -> None:
    plt.rcParams.update(
        {
            "figure.facecolor": "#0f0e0d",
            "axes.facecolor": "#1a1917",
            "axes.edgecolor": "#3a3835",
            "axes.labelcolor": "#f0ede8",
            "xtick.color": "#a09890",
            "ytick.color": "#a09890",
            "text.color": "#f0ede8",
            "axes.titlecolor": "#d4a844",
            "grid.color": "#2f2d2a",
            "font.size": 11,
            "axes.titlesize": 13,
            "axes.titleweight": "bold",
        }
    )


def chart_merge_rate_by_size(df: pd.DataFrame) -> None:
    buckets = pd.cut(
        df["churn"],
        bins=[-1, 10, 50, 200, 1000, 10_000, 10_000_000],
        labels=["1-10", "11-50", "51-200", "201-1k", "1k-10k", "10k+"],
    )
    g = df.groupby(buckets, observed=True).agg(merge_rate=("merged", "mean"), n=("merged", "size"))
    fig, ax = plt.subplots(figsize=(9, 4.5))
    bars = ax.bar(g.index.astype(str), g["merge_rate"] * 100, color="#d4a844", edgecolor="#b8901e")
    ax.set_ylabel("Merge rate (%)")
    ax.set_xlabel("PR size (lines changed)")
    ax.set_title("Merge rate stays around 65% until you hit 1,000+ lines")
    ax.set_ylim(0, 100)
    for bar, count in zip(bars, g["n"]):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 1.5,
            f"n={count}",
            ha="center",
            color="#6a6460",
            fontsize=9,
        )
    fig.tight_layout()
    fig.savefig(CHARTS_DIR / "merge_rate_by_size.png", dpi=160)
    plt.close(fig)


def chart_time_to_merge_by_language(df: pd.DataFrame) -> None:
    merged = df[df["merged"] & (df["time_to_merge_h"] > 0) & (df["time_to_merge_h"] < 24 * 365)]
    order = merged.groupby("language")["time_to_merge_h"].median().sort_values().index.tolist()
    data = [merged[merged["language"] == lang]["time_to_merge_h"].values for lang in order]

    fig, ax = plt.subplots(figsize=(9, 4.5))
    bp = ax.boxplot(
        data,
        labels=order,
        showfliers=False,
        patch_artist=True,
        medianprops={"color": "#0f0e0d", "linewidth": 1.5},
        whiskerprops={"color": "#4a4845"},
        capprops={"color": "#4a4845"},
    )
    for patch in bp["boxes"]:
        patch.set_facecolor("#4a8fc1")
        patch.set_edgecolor("#3a9e8a")
    ax.set_yscale("log")
    ax.set_ylabel("Hours from open to merge (log)")
    ax.set_title("Time to merge by language (whiskers hide outliers)")
    ax.grid(True, axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(CHARTS_DIR / "time_to_merge_by_language.png", dpi=160)
    plt.close(fig)


def chart_dow_pattern(df: pd.DataFrame) -> None:
    order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    g = df.groupby("day_of_week").agg(opened=("merged", "size"), merge_rate=("merged", "mean")).reindex(order)

    fig, ax1 = plt.subplots(figsize=(9, 4.5))
    bars = ax1.bar(order, g["opened"], color="#3a9e8a", edgecolor="#2a7e6a")
    ax1.set_ylabel("PRs opened", color="#3a9e8a")
    ax1.tick_params(axis="y", labelcolor="#3a9e8a")

    ax2 = ax1.twinx()
    ax2.plot(order, g["merge_rate"] * 100, color="#d4a844", marker="o", linewidth=2)
    ax2.set_ylabel("Merge rate (%)", color="#d4a844")
    ax2.tick_params(axis="y", labelcolor="#d4a844")
    ax2.set_ylim(0, 100)

    ax1.set_title("When are PRs opened, and which days get merged?")
    fig.tight_layout()
    fig.savefig(CHARTS_DIR / "dow_pattern.png", dpi=160)
    plt.close(fig)


def chart_association_impact(df: pd.DataFrame) -> None:
    # Collapse rare buckets and order by sample size.
    df = df.copy()
    df["assoc"] = df["author_association"].fillna("NONE")
    keep = ["MEMBER", "COLLABORATOR", "CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR", "NONE"]
    df = df[df["assoc"].isin(keep)]
    g = df.groupby("assoc").agg(merge_rate=("merged", "mean"), n=("merged", "size"))
    g = g.reindex(keep)

    fig, ax = plt.subplots(figsize=(9, 4.5))
    bars = ax.bar(
        [s.replace("_", " ").title() for s in g.index],
        g["merge_rate"] * 100,
        color="#8a5fc4",
        edgecolor="#6a4a9a",
    )
    ax.set_ylabel("Merge rate (%)")
    ax.set_title("If GitHub thinks you're a stranger, your PR is essentially dead")
    ax.set_ylim(0, 100)
    for bar, count in zip(bars, g["n"]):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 1.5,
            f"n={count}",
            ha="center",
            color="#6a6460",
            fontsize=9,
        )
    fig.tight_layout()
    fig.savefig(CHARTS_DIR / "author_association.png", dpi=160)
    plt.close(fig)


def chart_review_count(df: pd.DataFrame) -> None:
    df = df.copy()
    df["bucket"] = pd.cut(
        df["review_count"],
        bins=[-1, 0, 1, 3, 5, 10, 100],
        labels=["0", "1", "2-3", "4-5", "6-10", "11+"],
    )
    g = df.groupby("bucket", observed=True).agg(merge_rate=("merged", "mean"), n=("merged", "size"))
    fig, ax = plt.subplots(figsize=(9, 4.5))
    bars = ax.bar(g.index.astype(str), g["merge_rate"] * 100, color="#c45a3a", edgecolor="#a14a2a")
    ax.set_ylabel("Merge rate (%)")
    ax.set_xlabel("Number of formal reviews on the PR")
    ax.set_title("Review activity vs merge rate")
    ax.set_ylim(0, 100)
    for bar, count in zip(bars, g["n"]):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 1.5,
            f"n={count}",
            ha="center",
            color="#6a6460",
            fontsize=9,
        )
    fig.tight_layout()
    fig.savefig(CHARTS_DIR / "review_count.png", dpi=160)
    plt.close(fig)


def print_summary(df: pd.DataFrame, con: duckdb.DuckDBPyConnection) -> None:
    print("\n=== Summary ===")
    print(f"Total PRs: {len(df):,}")
    print(f"Merged:    {df['merged'].sum():,} ({df['merged'].mean()*100:.1f}%)")
    print(f"Repos:     {df['repo'].nunique()}")
    print(f"Languages: {sorted(df['language'].unique())}")
    print(f"Date range: {df['created_at'].min().date()}  ->  {df['created_at'].max().date()}")

    print("\n=== Time to merge (median hours, by language) ===")
    print(
        con.execute(
            """
            SELECT language,
                   COUNT(*) AS merged_prs,
                   ROUND(median(time_to_merge_h), 1) AS median_h,
                   ROUND(quantile_cont(time_to_merge_h, 0.9), 1) AS p90_h
            FROM df
            WHERE merged AND time_to_merge_h > 0
            GROUP BY language
            ORDER BY median_h
        """
        ).fetchdf().to_string(index=False)
    )

    print("\n=== Merge rate by PR size ===")
    print(
        con.execute(
            """
            SELECT CASE
                     WHEN churn <= 10 THEN '1-10'
                     WHEN churn <= 50 THEN '11-50'
                     WHEN churn <= 200 THEN '51-200'
                     WHEN churn <= 1000 THEN '201-1k'
                     WHEN churn <= 10000 THEN '1k-10k'
                     ELSE '10k+'
                   END AS bucket,
                   COUNT(*) AS n,
                   ROUND(AVG(CAST(merged AS DOUBLE)) * 100, 1) AS merge_rate_pct
            FROM df
            GROUP BY bucket
            ORDER BY MIN(churn)
        """
        ).fetchdf().to_string(index=False)
    )

    print("\n=== Merge rate by author association ===")
    print(
        con.execute(
            """
            SELECT COALESCE(author_association, 'NONE') AS assoc,
                   COUNT(*) AS n,
                   ROUND(AVG(CAST(merged AS DOUBLE)) * 100, 1) AS merge_rate_pct
            FROM df
            GROUP BY assoc
            HAVING n >= 50
            ORDER BY merge_rate_pct DESC
        """
        ).fetchdf().to_string(index=False)
    )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--raw", default="data/raw")
    p.add_argument("--parquet", default="data/prs.parquet")
    args = p.parse_args()

    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    Path("data").mkdir(exist_ok=True)

    df = load_raw(Path(args.raw))
    df.to_parquet(args.parquet, index=False)
    print(f"loaded {len(df):,} PRs from {df['repo'].nunique()} repos")
    print(f"saved -> {args.parquet}")

    con = duckdb.connect()
    con.register("df", df)
    print_summary(df, con)

    setup_style()
    chart_merge_rate_by_size(df)
    chart_time_to_merge_by_language(df)
    chart_dow_pattern(df)
    chart_association_impact(df)
    chart_review_count(df)
    print(f"\ncharts -> {CHARTS_DIR}/")


if __name__ == "__main__":
    main()
