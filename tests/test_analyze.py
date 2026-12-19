"""Unit tests for analyze.load_raw on a tiny inline JSONL fixture.

These run in CI without hitting the GitHub API.
"""

import json

import pandas as pd
import pytest

from analyze import load_raw


def _pr(number, created, closed, merged=None, author=("alice", "User"), **kw):
    node = {
        "_repo_owner": "acme", "_repo_name": "widgets", "_repo_language": "Go",
        "number": number, "title": f"PR {number}", "bodyText": "fixes a bug",
        "author": {"login": author[0], "__typename": author[1]} if author else None,
        "authorAssociation": "CONTRIBUTOR",
        "createdAt": created, "closedAt": closed, "mergedAt": merged,
        "isDraft": False, "additions": 10, "deletions": 5, "changedFiles": 2,
        "commits": {"totalCount": 1}, "comments": {"totalCount": 0},
        "reviews": {"totalCount": 1, "nodes": []},
    }
    node.update(kw)
    return node


@pytest.fixture
def raw_dir(tmp_path):
    prs = [
        _pr(1, "2025-03-03T10:00:00Z", "2025-03-03T16:00:00Z", "2025-03-03T16:00:00Z"),
        _pr(2, "2025-03-04T09:00:00Z", "2025-03-06T09:00:00Z", None,
            additions=900, deletions=200, bodyText=None),
        # deleted GitHub account: author comes back as null
        _pr(3, "2025-03-08T23:30:00Z", "2025-03-09T00:30:00Z", "2025-03-09T00:30:00Z",
            author=None, commits=None, reviews=None),
    ]
    with (tmp_path / "acme__widgets.jsonl").open("w") as f:
        for pr in prs:
            f.write(json.dumps(pr) + "\n")
        f.write("null\n")  # GraphQL can return null nodes; they are skipped
    return tmp_path


def test_flattens_one_row_per_pr(raw_dir):
    df = load_raw(raw_dir)
    assert df["number"].tolist() == [1, 2, 3]
    assert (df["repo"] == "acme/widgets").all()
    assert df["author"].tolist()[:2] == ["alice", "alice"]
    assert pd.isna(df.loc[2, "author"])
    assert df.loc[2, "commit_count"] == 0 and df.loc[2, "review_count"] == 0
    assert df.loc[1, "body_len"] == 0


def test_derived_metrics(raw_dir):
    df = load_raw(raw_dir)
    assert df["merged"].tolist() == [True, False, True]
    assert df["churn"].tolist() == [15, 1100, 15]
    assert df["time_to_close_h"].tolist() == pytest.approx([6.0, 48.0, 1.0])
    assert df.loc[0, "time_to_merge_h"] == pytest.approx(6.0)
    assert pd.isna(df.loc[1, "time_to_merge_h"])
    # day/hour are bucketed in UTC
    assert df["day_of_week"].tolist() == ["Monday", "Tuesday", "Saturday"]
    assert df["hour_utc"].tolist() == [10, 9, 23]
