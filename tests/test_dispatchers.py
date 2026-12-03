from unittest.mock import MagicMock, patch

import requests

from tools.dispatchers import dispatch_webhooks, send_discord_webhook, send_slack_webhook
from tools.mailer import render_newsletter_html


def test_render_newsletter_html():
    sample_issues = [
        {
            "title": "Add streaming support to FastAPI agent",
            "url": "https://github.com/test/agent/issues/42",
            "repo": "test/agent",
            "score": 9,
            "difficulty": "intermediate",
            "labels": ["enhancement", "good first issue"],
            "explanation": "Perfect match for Python async and FastAPI development.",
            "implementation_hint": "Check router.py and implement StreamingResponse.",
        }
    ]
    html = render_newsletter_html(
        issues=sample_issues, title="IssueHawk Test Report", profile_name="Test Developer"
    )

    assert "IssueHawk Test Report" in html
    assert "Add streaming support to FastAPI agent" in html
    assert "9/10 Match" in html
    assert "test/agent" in html
    assert "Check router.py and implement StreamingResponse" in html
    assert "Test Developer" in html


@patch("requests.post")
def test_send_discord_webhook(mock_post):
    mock_resp = MagicMock()
    mock_resp.status_code = 204
    mock_post.return_value = mock_resp

    issues = [
        {
            "title": "Fix React hook warning",
            "url": "https://github.com/react/app/issues/1",
            "repo": "react/app",
            "score": 8,
            "impact_score": 9,
            "foundation": "GSoC",
            "difficulty": "beginner",
            "portfolio_rationale": "Solid React internals fix.",
            "explanation": "Great React task",
            "implementation_hint": "Wrap useEffect dependencies",
        }
    ]

    success = send_discord_webhook("https://discord.com/api/webhooks/test", issues, "Test Dev")
    assert success is True
    assert mock_post.called
    payload = mock_post.call_args[1]["json"]
    assert "embeds" in payload
    assert len(payload["embeds"]) == 1

    embed = payload["embeds"][0]
    assert embed["title"] == "#1. Fix React hook warning"
    assert embed["color"] == 0x22C55E
    assert "⭐ **Portfolio Uplift:** Solid React internals fix." in embed["description"]
    assert "💡 **Where to start:** Wrap useEffect dependencies" in embed["description"]
    field_names = {f["name"]: f["value"] for f in embed["fields"]}
    assert field_names["Match Score"] == "**8/10**"
    assert field_names["Foundation / Program"] == "🏆 **GSoC**"
    assert field_names["Portfolio Impact"] == "🚀 **9/10**"


@patch("requests.post")
def test_send_discord_webhook_formatting_limits_and_colors(mock_post):
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_post.return_value = mock_resp

    long_title = "X" * 250
    issues = [
        {
            "title": long_title,
            "url": f"https://github.com/org/repo/issues/{i}",
            "repo": "org/repo",
            "score": s,
        }
        for i, s in enumerate([7, 4] + [9] * 10, start=1)
    ]

    success = send_discord_webhook("https://discord.com/api/webhooks/test", issues, "Alice")
    assert success is True
    payload = mock_post.call_args[1]["json"]
    assert "(12 opportunities found)" in payload["content"]
    # Discord caps embeds at 10 per message
    assert len(payload["embeds"]) == 10
    assert payload["embeds"][0]["title"] == f"#1. {'X' * 200}"
    assert payload["embeds"][0]["color"] == 0x4F46E5  # score 7 -> indigo
    assert payload["embeds"][1]["color"] == 0xF59E0B  # score 4 -> amber


@patch("requests.post")
def test_send_discord_webhook_edge_and_error_cases(mock_post):
    assert send_discord_webhook("", [{"title": "x"}]) is False
    assert send_discord_webhook("https://discord.com/api/webhooks/test", []) is True
    mock_post.assert_not_called()

    mock_resp = MagicMock()
    mock_resp.status_code = 500
    mock_resp.text = "Internal Error"
    mock_post.return_value = mock_resp
    assert send_discord_webhook("https://discord.com/api/webhooks/test", [{"title": "x"}]) is False

    mock_post.side_effect = requests.exceptions.Timeout("timed out")
    assert send_discord_webhook("https://discord.com/api/webhooks/test", [{"title": "x"}]) is False


@patch("requests.post")
def test_send_slack_webhook(mock_post):
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_post.return_value = mock_resp

    issues = [
        {
            "title": "Implement LangGraph checkpointing",
            "url": "https://github.com/langchain/graph/issues/5",
            "repo": "langchain/graph",
            "foundation": "CNCF",
            "score": 10,
            "difficulty": "advanced",
            "portfolio_rationale": "Demonstrates stateful graph persistence.",
            "explanation": "Exact match for LangGraph profile",
            "implementation_hint": "Add SqliteSaver integration",
        }
    ]

    success = send_slack_webhook("https://hooks.slack.com/services/test", issues, "Test Dev")
    assert success is True
    assert mock_post.called
    payload = mock_post.call_args[1]["json"]
    assert "blocks" in payload
    assert payload["blocks"][0]["type"] == "header"
    assert "Test Dev" in payload["blocks"][0]["text"]["text"]

    section_text = payload["blocks"][2]["text"]["text"]
    assert (
        "*<https://github.com/langchain/graph/issues/5|#1. Implement LangGraph checkpointing>* `[CNCF]` — *10/10 Match*"
        in section_text
    )
    assert "*Repo:* `langchain/graph`" in section_text
    assert "*Portfolio Uplift:* Demonstrates stateful graph persistence." in section_text
    assert "*Why:* Exact match for LangGraph profile" in section_text
    assert "*Hint:* Add SqliteSaver integration" in section_text


@patch("requests.post")
def test_send_slack_webhook_caps_and_failures(mock_post):
    assert send_slack_webhook("", [{"title": "x"}]) is False
    assert send_slack_webhook("https://hooks.slack.com/services/test", []) is True
    mock_post.assert_not_called()

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_post.return_value = mock_resp

    issues = [
        {
            "title": f"Issue {i}",
            "url": f"https://github.com/org/repo/issues/{i}",
            "repo": "org/repo",
            "score": 8,
        }
        for i in range(12)
    ]
    assert send_slack_webhook("https://hooks.slack.com/services/test", issues, "Dev") is True
    payload = mock_post.call_args[1]["json"]
    # 1 header + 1 initial divider + 10 * (section + divider) = 22 blocks
    assert len(payload["blocks"]) == 22

    mock_resp.status_code = 400
    mock_resp.text = "invalid_payload"
    assert send_slack_webhook("https://hooks.slack.com/services/test", issues[:1], "Dev") is False

    mock_post.side_effect = requests.exceptions.ConnectionError("network down")
    assert send_slack_webhook("https://hooks.slack.com/services/test", issues[:1], "Dev") is False


@patch("tools.dispatchers.send_slack_webhook", return_value=False)
@patch("tools.dispatchers.send_discord_webhook", return_value=True)
def test_dispatch_webhooks_routing(mock_discord, mock_slack, monkeypatch):
    monkeypatch.delenv("DISCORD_WEBHOOK_URL", raising=False)
    monkeypatch.delenv("SLACK_WEBHOOK_URL", raising=False)
    assert dispatch_webhooks([{"title": "A"}], "Dev") == {}

    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.example/hook")
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://slack.example/hook")
    results = dispatch_webhooks([{"title": "A"}], "Dev")

    assert results == {"discord": True, "slack": False}
    mock_discord.assert_called_once_with("https://discord.example/hook", [{"title": "A"}], "Dev")
    mock_slack.assert_called_once_with("https://slack.example/hook", [{"title": "A"}], "Dev")
