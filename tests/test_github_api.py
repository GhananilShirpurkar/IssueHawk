from unittest.mock import MagicMock, patch

import requests

from tools.github_api import (
    GITHUB_API_URL,
    RATE_LIMIT_PAUSE,
    _build_query,
    fetch_foundation_issues,
    fetch_github_issues,
    fetch_issues_from_repositories,
)


def test_build_query_clauses_and_limits():
    query = _build_query(
        languages=["python", "go"],
        topics=["t1", "t2", "t3", "t4", "t5", "t6"],
        labels=["help wanted", "enhancement", "RFC", "extra"],
        min_stars=100,
    )

    assert "is:issue state:open no:assignee" in query
    assert '(label:"help wanted" OR label:"enhancement" OR label:"RFC")' in query
    assert 'label:"extra"' not in query
    assert "language:python" in query
    assert "language:go" in query
    assert "topic:t5" in query
    assert "topic:t6" not in query
    assert "stars:>=100" in query


def test_fetch_github_issues_token_auth_and_pagination(monkeypatch):
    monkeypatch.setenv("ACCESS_TOKEN_GITHUB", "primary-tok")
    monkeypatch.setenv("GITHUB_TOKEN", "secondary-tok")

    mock_resp = MagicMock()
    mock_resp.ok = True
    mock_resp.status_code = 200
    mock_resp.headers = {"X-RateLimit-Remaining": "25", "X-RateLimit-Reset": "0"}
    mock_resp.json.return_value = {
        "items": [
            {
                "id": 101,
                "title": "Optimize scheduler queue",
                "html_url": "https://github.com/kubernetes/kubernetes/issues/101",
                "repository_url": "https://api.github.com/repos/kubernetes/kubernetes",
                "labels": [{"name": "help wanted"}, {"name": "sig/scheduling"}],
                "body": "  Improve queue throughput  ",
                "assignees": [{"login": "octocat"}],
                "comments": 3,
            }
        ]
    }

    with patch("tools.github_api.requests.get", return_value=mock_resp) as mock_get:
        issues = fetch_github_issues(["go"], ["kubernetes"], limit=100)

    assert len(issues) == 1
    assert issues[0]["repo"] == "kubernetes/kubernetes"
    assert issues[0]["foundation"] == "CNCF"
    assert issues[0]["labels"] == ["help wanted", "sig/scheduling"]
    assert issues[0]["assignees"] == ["octocat"]
    assert issues[0]["body"] == "Improve queue throughput"
    assert issues[0]["source"] == "github_search"

    call_args = mock_get.call_args
    assert call_args.args[0] == GITHUB_API_URL
    assert call_args.kwargs["headers"]["Authorization"] == "Bearer primary-tok"
    # per_page is capped at 50 even when limit=100
    assert call_args.kwargs["params"]["per_page"] == 50
    assert call_args.kwargs["params"]["page"] == 1
    assert call_args.kwargs["params"]["sort"] == "updated"
    assert call_args.kwargs["params"]["order"] == "desc"


def test_fetch_github_issues_fallback_token_and_unauthenticated(monkeypatch):
    monkeypatch.delenv("ACCESS_TOKEN_GITHUB", raising=False)
    monkeypatch.setenv("GITHUB_TOKEN", "fallback-tok")

    mock_resp = MagicMock(
        ok=True,
        status_code=200,
        headers={"X-RateLimit-Remaining": "10"},
        json=lambda: {"items": []},
    )

    with patch("tools.github_api.requests.get", return_value=mock_resp) as mock_get:
        fetch_github_issues(["python"], ["fastapi"], limit=15)
    assert mock_get.call_args.kwargs["headers"]["Authorization"] == "Bearer fallback-tok"
    assert mock_get.call_args.kwargs["params"]["per_page"] == 15

    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    with patch("tools.github_api.requests.get", return_value=mock_resp) as mock_get:
        fetch_github_issues(["python"], ["fastapi"])
    assert "Authorization" not in mock_get.call_args.kwargs["headers"]


def test_fetch_github_issues_rate_limit_retry_and_errors(monkeypatch):
    monkeypatch.setenv("ACCESS_TOKEN_GITHUB", "tok")

    rate_limited_resp = MagicMock()
    rate_limited_resp.ok = False
    rate_limited_resp.status_code = 403
    rate_limited_resp.headers = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1200"}

    retry_ok_resp = MagicMock()
    retry_ok_resp.ok = True
    retry_ok_resp.status_code = 200
    retry_ok_resp.headers = {"X-RateLimit-Remaining": "29"}
    retry_ok_resp.json.return_value = {
        "items": [
            {
                "id": 202,
                "title": "After wait",
                "html_url": "https://github.com/org/repo/issues/202",
                "repository_url": "https://api.github.com/repos/org/repo",
                "labels": [],
                "body": "",
                "assignees": [],
                "comments": 0,
            }
        ]
    }

    with (
        patch("tools.github_api.time.time", return_value=1000),
        patch("tools.github_api.time.sleep") as mock_sleep,
        patch(
            "tools.github_api.requests.get", side_effect=[rate_limited_resp, retry_ok_resp]
        ) as mock_get,
    ):
        issues = fetch_github_issues(["python"], ["agents"])

    assert len(issues) == 1
    assert issues[0]["id"] == 202
    assert mock_get.call_count == 2
    mock_sleep.assert_called_once_with(RATE_LIMIT_PAUSE)

    # 403 without remaining == 0 returns []
    forbidden_resp = MagicMock(
        ok=False, status_code=403, headers={"X-RateLimit-Remaining": "5"}, text="Forbidden"
    )
    with patch("tools.github_api.requests.get", return_value=forbidden_resp):
        assert fetch_github_issues(["python"], ["agents"]) == []

    # Network error returns []
    with patch(
        "tools.github_api.requests.get", side_effect=requests.exceptions.Timeout("timed out")
    ):
        assert fetch_github_issues(["python"], ["agents"]) == []


def test_fetch_issues_from_repositories_filtering_rate_limit_and_caps(monkeypatch):
    monkeypatch.setenv("ACCESS_TOKEN_GITHUB", "repo-tok")

    rate_limited = MagicMock(
        ok=False,
        status_code=403,
        headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1005"},
    )
    repo_ok = MagicMock(
        ok=True,
        status_code=200,
        headers={"X-RateLimit-Remaining": "4999"},
        json=lambda: [
            {
                "id": 1,
                "title": "PR item",
                "html_url": "https://github.com/apache/arrow/pull/1",
                "pull_request": {},
            },
            {
                "id": 2,
                "title": "Real issue",
                "html_url": "https://github.com/apache/arrow/issues/2",
                "labels": [{"name": "help wanted"}],
                "body": "Fix IPC alignment",
                "assignees": [],
                "comments": 1,
            },
            {
                "id": 3,
                "title": "Extra issue",
                "html_url": "https://github.com/apache/arrow/issues/3",
                "labels": [],
                "body": "",
                "assignees": [],
                "comments": 0,
            },
        ],
    )

    repos = [
        {"repo": "invalid-repo-name"},
        {"repo": "apache/arrow", "label": "help wanted"},
        {"repo": "custom/repo", "label": "bug"},
    ]

    with (
        patch("tools.github_api.time.time", return_value=1000),
        patch("tools.github_api.time.sleep") as mock_sleep,
        patch(
            "tools.github_api.requests.get", side_effect=[rate_limited, repo_ok, repo_ok]
        ) as mock_get,
    ):
        issues = fetch_issues_from_repositories(repos, max_results=2, labels=["enhancement"])

    # wait = (1005 - 1000) + 1 = 6 seconds
    mock_sleep.assert_called_once_with(6)
    assert mock_get.call_count == 3  # 2 for apache/arrow (retry) + 1 for custom/repo
    assert len(issues) == 2
    assert all("pull_request" not in i["url"] for i in issues)
    assert issues[0]["foundation"] == "Apache"
    assert issues[0]["source"] == "foundation_repo"


def test_fetch_foundation_issues_delegates_to_repo_fetcher():
    with patch(
        "tools.github_api.fetch_issues_from_repositories", return_value=[{"id": 1}]
    ) as mock_fetch:
        res = fetch_foundation_issues(["cncf"], tier="mentorship_ready", limit=12)

    assert res == [{"id": 1}]
    mock_fetch.assert_called_once()
    called_repos = mock_fetch.call_args.args[0]
    assert any(r["repo"] == "kubernetes/kubernetes" for r in called_repos)
    assert mock_fetch.call_args.kwargs["max_results"] == 12
    assert "lfx-mentorship" in mock_fetch.call_args.kwargs["labels"]
