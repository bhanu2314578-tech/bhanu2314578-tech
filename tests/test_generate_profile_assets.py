import unittest
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts import generate_profile_assets as assets


class ProfileAssetTests(unittest.TestCase):
    def test_repository_listing_paginates_until_short_page(self):
        first_page = [{"full_name": f"bhanu2314578-tech/repo-{index}", "private": False} for index in range(100)]
        second_page = [{"full_name": "bhanu2314578-tech/final", "private": False}]
        with patch.object(assets, "api_get", side_effect=[first_page, second_page]) as request:
            repositories = assets.get_repositories()

        self.assertEqual(len(repositories), 101)
        self.assertEqual(request.call_count, 2)

    def test_language_rate_limit_stops_followup_requests_and_marks_data_incomplete(self):
        repositories = [
            {"full_name": f"bhanu2314578-tech/repo-{index}", "fork": False}
            for index in range(3)
        ]
        with patch.object(
            assets,
            "get_repo_languages",
            side_effect=assets.GitHubAPIError("rate limited", status_code=403),
        ) as request:
            totals, per_repository, complete = assets.collect_language_bytes(repositories)

        self.assertFalse(complete)
        self.assertEqual(request.call_count, 1)
        self.assertEqual(dict(totals), {})
        self.assertEqual(per_repository, {})

    def test_contribution_streaks_use_consecutive_days_and_expire(self):
        days = [
            {"date": "2026-01-01", "contributionCount": 1},
            {"date": "2026-01-02", "contributionCount": 2},
            {"date": "2026-01-03", "contributionCount": 0},
            {"date": "2026-01-04", "contributionCount": 1},
            {"date": "2026-01-05", "contributionCount": 1},
            {"date": "2026-01-06", "contributionCount": 1},
        ]

        active = assets.calculate_contribution_stats(days, today=date(2026, 1, 6))
        expired = assets.calculate_contribution_stats(days, today=date(2026, 1, 8))

        self.assertEqual(active, {"total": 6, "current_streak": 3, "longest_streak": 3})
        self.assertEqual(expired["current_streak"], 0)
        self.assertEqual(expired["longest_streak"], 3)

    def test_incomplete_language_data_does_not_show_partial_percentages(self):
        svg = assets.build_language_chart(
            Counter({"Python": 100}),
            complete=False,
            updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        )

        self.assertIn("LANGUAGE DATA UNAVAILABLE", svg)
        self.assertIn("Complete public language data is unavailable", svg)
        self.assertNotIn("Python", svg)
        self.assertNotIn("%</text>", svg)

    def test_incomplete_refresh_preserves_existing_language_snapshot(self):
        with TemporaryDirectory() as directory:
            output_dir = Path(directory)
            language_path = output_dir / "language-stats.svg"
            language_path.write_text("last complete snapshot", encoding="utf-8")
            with (
                patch.object(assets, "OUTPUT_DIR", output_dir),
                patch.object(assets, "load_featured_projects", return_value=[]),
                patch.object(assets, "api_get", side_effect=[{"login": "user"}, []]),
                patch.object(assets, "get_repositories", return_value=[]),
                patch.object(
                    assets,
                    "collect_language_bytes",
                    return_value=(Counter(), {}, False),
                ),
                patch.object(assets, "fetch_project_metadata", return_value={}),
                patch.object(assets, "get_contribution_stats", return_value=None),
                patch.object(assets, "build_profile_dashboard", return_value=""),
                patch.object(assets, "build_project_cards", return_value=""),
                patch.object(assets, "build_activity", return_value=""),
                patch.object(assets, "build_streak_svg", return_value=""),
                patch.object(assets, "build_language_chart") as build_language_chart,
                patch.object(assets, "write_if_changed") as write_if_changed,
            ):
                self.assertEqual(assets.main(), 0)

            build_language_chart.assert_not_called()
            self.assertEqual(language_path.read_text(encoding="utf-8"), "last complete snapshot")
            self.assertNotIn(language_path, [call.args[0] for call in write_if_changed.call_args_list])

    def test_missing_project_metadata_does_not_invent_statistics(self):
        project = {"repository": "bhanu2314578-tech/example", "label": "Example"}
        svg = assets.build_project_cards(
            [project],
            {"bhanu2314578-tech/example": None},
            {},
            datetime(2026, 1, 1, tzinfo=timezone.utc),
        )

        self.assertIn("Repository metadata unavailable", svg)
        self.assertNotIn("STARS 0", svg)
        self.assertNotIn("FORKS 0", svg)

    def test_activity_distinguishes_pushes_from_repository_timestamp_updates(self):
        event = {
            "id": "event-1",
            "type": "PushEvent",
            "created_at": "2026-01-06T12:00:00Z",
            "repo": {"name": "bhanu2314578-tech/example"},
            "payload": {"commits": [{}, {}]},
        }
        repository = {
            "full_name": "bhanu2314578-tech/example",
            "fork": False,
            "updated_at": "2026-01-06T11:00:00Z",
        }
        svg = assets.build_activity(
            [event, event],
            [repository],
            datetime(2026, 1, 6, tzinfo=timezone.utc),
        )

        self.assertEqual(svg.count("PUBLIC PUSH EVENT"), 1)
        self.assertIn("REPOSITORY METADATA UPDATE", svg)
        self.assertIn("not proof of a code contribution", svg)

    def test_project_description_is_escaped_before_svg_output(self):
        project = {"repository": "bhanu2314578-tech/example", "label": "Example"}
        repository = {
            "description": "<script>alert(1)</script>",
            "language": "Python",
            "stargazers_count": 0,
            "forks_count": 0,
            "updated_at": "2026-01-06T12:00:00Z",
        }
        svg = assets.build_project_cards(
            [project],
            {"bhanu2314578-tech/example": repository},
            {},
            datetime(2026, 1, 6, tzinfo=timezone.utc),
        )

        self.assertIn("&lt;script&gt;", svg)
        self.assertNotIn("<script>", svg)


if __name__ == "__main__":
    unittest.main()
