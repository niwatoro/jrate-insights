import unittest
from datetime import date
from unittest.mock import patch

from app.main import app
from data.ingest import parse_boj_decision_dates

SCHEDULE = """
<p>12月24日（木）・25日（金）</p>
<table>
  <caption>表　2026年</caption>
  <tr><th>開催日および結果</th><th>議事要旨</th></tr>
  <tr><td><a href="#">1月22日（木）・23日（金）</a></td></tr>
  <tr><td>12月17日（木）・18日（金）</td><td>2027年1月27日（水）</td></tr>
</table>
<table>
  <caption>表　2027年</caption>
  <tr><td>1月21日（木）・22日（金）</td><td>3月24日（水）</td></tr>
</table>
"""


class BojDecisionDateTests(unittest.TestCase):
    """Cover schedule parsing and the rate model's use of decision dates."""

    def test_december_uses_final_day_and_keeps_years_separate(self) -> None:
        """Ignore other columns and do not carry last year's dates forward."""
        self.assertEqual(
            parse_boj_decision_dates(SCHEDULE, as_of=date(2026, 12, 11)),
            ["2026-12-18", "2027-01-22"],
        )

    def test_rollover_keeps_decision_day_then_advances(self) -> None:
        """Keep the decision day through the end of that date in Japan."""
        for today, expected in [
            (date(2026, 12, 18), ["2026-12-18", "2027-01-22"]),
            (date(2026, 12, 19), ["2027-01-22"]),
            (date(2027, 1, 1), ["2027-01-22"]),
            (date(2027, 1, 23), []),
        ]:
            with self.subTest(today=today):
                self.assertEqual(parse_boj_decision_dates(SCHEDULE, today), expected)

    def test_single_day_and_cross_month_meetings(self) -> None:
        """Handle meetings that are not two days in the same month."""
        html = """
        <table><caption>表　2027年</caption>
          <tr><td>1月15日（金）</td></tr>
          <tr><td>1月31日（日）・2月1日（月）</td></tr>
          <tr><td>2月30日（火）</td></tr>
        </table>
        """
        self.assertEqual(
            parse_boj_decision_dates(html, date(2027, 1, 1)),
            ["2027-01-15", "2027-02-01"],
        )

    def test_rate_api_uses_decision_date(self) -> None:
        """Use the model's 2W tenor when the decision moves to Friday."""
        as_of = date(2026, 12, 11)
        market_data = {
            "source_date": "2026/12/11",
            "rates": [
                {"tenor": "1D", "rate": 1.228},
                {"tenor": "1W", "rate": 1.26158},
                {"tenor": "2W", "rate": 1.365},
            ],
            "boj_meetings": parse_boj_decision_dates(SCHEDULE, as_of=as_of),
        }
        with patch("app.main.load_data", return_value=market_data):
            response = app.test_client().get("/api/data")
        self.assertEqual(response.status_code, 200)
        result = response.get_json()["rate_probabilities"]
        self.assertEqual(result["next_meeting_date"], "2026-12-18")
        self.assertEqual(result["days_to_meeting"], 7)
        self.assertAlmostEqual(result["implied_rate"], 1.612, places=3)
