from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import arakawa_daily_summary as summary

JST = timezone(timedelta(hours=9))


class DailySummaryTests(unittest.TestCase):
    def test_yesterday_is_the_previous_jst_date(self):
        now = datetime(2027, 1, 1, 0, 2, tzinfo=JST)
        self.assertEqual(summary.yesterday_jst(now), date(2026, 12, 31))

    def test_bridge_runs_are_not_counted_as_scans(self):
        def getter(url, token):
            if url.endswith("/jobs?per_page=20") and "/runs/1/" in url:
                return {"jobs": [{"name": "run", "conclusion": "success"}]}
            if url.endswith("/jobs?per_page=20") and "/runs/2/" in url:
                return {"jobs": [{"name": "run", "conclusion": "skipped"}, {"name": "bridge", "conclusion": "success"}]}
            if url.endswith("/jobs?per_page=20"):
                return {"jobs": [{"name": "run", "conclusion": "failure"}]}
            return {"workflow_runs": [{"id": 1}, {"id": 2}, {"id": 3}]}

        counts = summary.count_scans("example/arakawa-bot", "token", date(2026, 12, 31), getter)
        self.assertEqual(counts, {"executed": 2, "success": 1, "failure": 1})

    def test_summary_lists_only_the_counts(self):
        body = summary.summary_body(date(2026, 12, 31), {"executed": 4, "success": 3, "failure": 1})
        self.assertEqual(body, "2026-12-31 の実行結果\n\n実行: 4\n成功: 3\n失敗: 1\n")

    def test_marker_prevents_a_second_send(self):
        with tempfile.TemporaryDirectory() as folder:
            marker = Path(folder) / "sent"
            with patch.object(summary, "MARKER", marker):
                summary.mark_sent(date(2026, 12, 31))
                self.assertTrue(summary.already_sent(date(2026, 12, 31)))
                self.assertFalse(summary.already_sent(date(2027, 1, 1)))


if __name__ == "__main__":
    unittest.main()
