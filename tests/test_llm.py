import json
from unittest.mock import MagicMock, patch

import config
from tools.llm import IssueScoreBatch, score_issues
from tools.profile import DeveloperProfile


def test_score_issues_empty_list():
    assert score_issues([]) == []


def test_score_issues_no_api_key_fallback(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", None)
    profile = DeveloperProfile(tier="core_contributor")  # maps skill_level -> "advanced"
    issues = [
        {
            "url": "https://github.com/org/repo/issues/1",
            "repo": "org/repo",
            "title": "Refactor worker queue",
            "labels": ["enhancement"],
            "body": "Improve concurrency handling.",
        }
    ]

    with patch("tools.llm.get_gemini_client") as mock_get_client:
        result = score_issues(issues, profile=profile)

    mock_get_client.assert_called_once()
    assert len(result) == 1
    assert result[0]["score"] == 6
    assert result[0]["impact_score"] == 6
    assert "no Gemini API key" in result[0]["explanation"]
    assert result[0]["difficulty"] == "advanced"


def test_score_issues_parses_and_sorts_by_weighted_rubric(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    profile = DeveloperProfile(tier="core_contributor", skills=["FastAPI", "Python"])

    issues = [
        {
            "url": "https://github.com/org/repo/issues/low",
            "repo": "org/repo",
            "title": "Minor logging tweak",
            "labels": ["bug"],
            "body": "Adjust log message.",
        },
        {
            "url": "https://github.com/kubernetes/kubernetes/issues/99",
            "repo": "kubernetes/kubernetes",
            "foundation": "CNCF",
            "title": "Implement adaptive rate limiter",
            "labels": ["help wanted", "enhancement"],
            "body": "Redesign token bucket across controller loops.",
        },
        {
            "url": "https://github.com/org/repo/issues/mid",
            "repo": "org/repo",
            "title": "Add async retry support",
            "labels": ["enhancement"],
            "body": "Add exponential backoff.",
        },
    ]

    payload = {
        "scores": [
            {
                "url": "https://github.com/org/repo/issues/low",
                "score": 4,
                "impact_score": 3,
                "portfolio_rationale": "Routine patch with low portfolio uplift.",
                "explanation": "Small logging fix.",
                "implementation_hint": "Edit logger.py.",
                "difficulty": "beginner",
            },
            {
                "url": "https://github.com/org/repo/issues/mid",
                "score": 8,
                "impact_score": 6,  # 8*1.5 + 6 = 18.0
                "portfolio_rationale": "Solid async reliability improvement.",
                "explanation": "Matches Python async stack.",
                "implementation_hint": "Inspect client.py retry loop.",
                "difficulty": "intermediate",
            },
            {
                "url": "https://github.com/kubernetes/kubernetes/issues/99",
                "score": 9,
                "impact_score": 10,  # 9*1.5 + 10 = 23.5
                "portfolio_rationale": "Headline CNCF distributed systems contribution.",
                "explanation": "Strong fit for core architecture tier.",
                "implementation_hint": "Check pkg/controller/ratelimit.go.",
                "difficulty": "advanced",
            },
        ]
    }

    mock_client = MagicMock()
    mock_resp = MagicMock()
    mock_resp.text = json.dumps(payload)
    mock_client.models.generate_content.return_value = mock_resp

    with patch("tools.llm.get_gemini_client", return_value=mock_client):
        result = score_issues(issues, profile=profile)

    assert [item["url"] for item in result] == [
        "https://github.com/kubernetes/kubernetes/issues/99",
        "https://github.com/org/repo/issues/mid",
        "https://github.com/org/repo/issues/low",
    ]
    assert result[0]["impact_score"] == 10
    assert result[0]["difficulty"] == "advanced"
    assert "CNCF" in mock_client.models.generate_content.call_args.kwargs["contents"]
    call_cfg = mock_client.models.generate_content.call_args.kwargs["config"]
    assert call_cfg["response_schema"] is IssueScoreBatch
    assert mock_client.models.generate_content.call_args.kwargs["model"] == "gemini-2.5-flash"


def test_score_issues_batches_and_handles_missing_or_error_responses(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    profile = DeveloperProfile(tier="contributor")

    # 12 issues -> 2 batches (10 + 2)
    issues = [
        {
            "url": f"https://github.com/org/repo/issues/{i}",
            "repo": "org/repo",
            "title": f"Issue {i}",
            "labels": ["help wanted"],
            "body": "x" * 600,
        }
        for i in range(12)
    ]

    # Batch 1 succeeds, omitting issue 9 to test Unscored fallback
    batch1_resp = MagicMock()
    batch1_resp.text = json.dumps(
        {
            "scores": [
                {
                    "url": f"https://github.com/org/repo/issues/{i}",
                    "score": 8,
                    "impact_score": 7,
                    "portfolio_rationale": "Strong feature.",
                    "explanation": "Fits stack.",
                    "implementation_hint": "Check core.py.",
                    "difficulty": "intermediate",
                }
                for i in range(9)
            ]
        }
    )

    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [batch1_resp, RuntimeError("API 503")]

    with patch("tools.llm.get_gemini_client", return_value=mock_client):
        result = score_issues(issues, profile=profile)

    assert mock_client.models.generate_content.call_count == 2
    assert len(result) == 12

    by_url = {item["url"]: item for item in result}
    assert by_url["https://github.com/org/repo/issues/0"]["score"] == 8
    # Issue 9 was omitted from batch 1 JSON -> Unscored fallback
    assert by_url["https://github.com/org/repo/issues/9"]["score"] == 5
    assert by_url["https://github.com/org/repo/issues/9"]["explanation"] == "Unscored"
    # Issues 10 and 11 were in failing batch 2 -> error fallback
    assert by_url["https://github.com/org/repo/issues/10"]["score"] == 5
    assert "Failed to score" in by_url["https://github.com/org/repo/issues/10"]["explanation"]
