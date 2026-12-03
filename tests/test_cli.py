import sys
from unittest.mock import patch

import config
import main
from tools.profile import DeveloperProfile


def test_run_pipeline_dry_run_skips_email_webhooks_and_emailed_record(tmp_path):
    profile = DeveloperProfile(name="DryRun Dev", min_score=6, max_results=5)
    sample_issues = [
        {
            "id": "1",
            "url": "https://github.com/org/repo/issues/10",
            "repo": "org/repo",
            "title": "Add async batching",
            "labels": ["enhancement"],
            "assignees": [],
            "comments_count": 0,
            "score": 9,
            "impact_score": 8,
            "explanation": "Strong fit",
            "implementation_hint": "Check runner.py",
            "portfolio_rationale": "Great async feature",
            "difficulty": "intermediate",
        }
    ]
    report_file = tmp_path / "report_test.md"

    with (
        patch("main.load_profile", return_value=profile),
        patch(
            "main.get_developer_status",
            return_value={"tier": "core_contributor", "badge": "CORE", "color": "magenta"},
        ),
        patch("main.init_db"),
        patch("main.collect_all_issues", return_value=sample_issues),
        patch("main.is_duplicate", return_value=False),
        patch("main.triage_issues", return_value=(sample_issues, [])),
        patch("main.score_issues", return_value=sample_issues),
        patch(
            "main.generate_markdown_report",
            return_value=(str(report_file), "# Report"),
        ) as mock_report,
        patch("main.send_email") as mock_send_email,
        patch("main.dispatch_webhooks") as mock_webhooks,
        patch("main.record_evaluation") as mock_record,
        patch("main.export_stats_json") as mock_export_stats,
        patch("main.display_issue_table") as mock_table,
    ):
        main.run_pipeline(force=True, dry_run=True)

    mock_report.assert_called_once()
    mock_send_email.assert_not_called()
    mock_webhooks.assert_not_called()
    mock_record.assert_not_called()
    mock_export_stats.assert_not_called()
    mock_table.assert_called_once()


def test_cli_dry_run_skips_resend_env_validation(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "fake-gemini-key")
    monkeypatch.setattr(config, "RESEND_API_KEY", None)
    monkeypatch.setattr(config, "RECIPIENT_EMAIL", None)
    monkeypatch.setattr(sys, "argv", ["main.py", "--run-now", "--dry-run"])

    with patch("main.run_pipeline") as mock_run:
        main.main()

    mock_run.assert_called_once_with(profile_path=None, force=False, dry_run=True)


def test_cli_test_mail_dry_run_skips_all_api_keys_and_send(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "GEMINI_API_KEY", None)
    monkeypatch.setattr(config, "RESEND_API_KEY", None)
    monkeypatch.setattr(config, "RECIPIENT_EMAIL", None)
    monkeypatch.setattr(sys, "argv", ["main.py", "--test-mail", "--dry-run"])

    with (
        patch("main.load_profile", return_value=DeveloperProfile(name="Preview Dev")),
        patch(
            "main.generate_markdown_report",
            return_value=(str(tmp_path / "preview.md"), "# Preview"),
        ) as mock_report,
        patch("main.send_email") as mock_send_email,
    ):
        main.main()

    mock_report.assert_called_once()
    mock_send_email.assert_not_called()


def test_cli_export_stats(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["main.py", "--export-stats"])
    with patch(
        "main.export_stats_json",
        return_value={
            "reports_count": 3,
            "issues": {"total_tracked": 10, "emailed": 8},
        },
    ) as mock_export:
        main.main()

    mock_export.assert_called_once()
