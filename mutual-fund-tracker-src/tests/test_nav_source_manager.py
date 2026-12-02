import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from datetime import date

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import nav_source_manager as manager


class FakeDatabase:
    def __init__(self):
        self.values = {}

    def get_setting(self, key, default=None):
        return self.values.get(key, default)

    def set_setting(self, key, value):
        self.values[key] = str(value)


class NavSourceManagerTests(unittest.TestCase):
    def setUp(self):
        self.db = FakeDatabase()

    def test_defaults_keep_single_date_historical_url(self):
        config = manager.get_config(self.db, check_remote=False)
        self.assertEqual(
            "https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?frmdt={date}",
            config["historical_nav_urls"][0],
        )

    def test_remote_config_validation_accepts_supported_format(self):
        config = manager.validate_config({
            "schema_version": 1,
            "revision": 3,
            "latest_nav_urls": ["https://portal.amfiindia.com/spages/NAVAll.txt"],
            "historical_nav_urls": [
                "https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?frmdt={date}"
            ],
        })
        self.assertEqual(3, config["revision"])

    def test_historical_url_rejects_range_and_extra_query_parameters(self):
        base = "https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?frmdt={date}"
        for url in (
            base + "&todt={date}",
            base + "&tp=1",
            "https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?tp=1&frmdt={date}",
            "https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?fromdt={date}",
        ):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    manager._validate_endpoint(url, historical=True)

    def test_remote_config_rejects_non_amfi_or_http_urls(self):
        payload = dict(manager.DEFAULT_CONFIG)
        payload["latest_nav_urls"] = ["http://portal.amfiindia.com/NAVAll.txt"]
        with self.assertRaises(ValueError):
            manager.validate_config(payload)
        payload = dict(manager.DEFAULT_CONFIG)
        payload["historical_nav_urls"] = ["https://example.com/history?date={date}"]
        with self.assertRaises(ValueError):
            manager.validate_config(payload)

    def test_manual_mode_persists_primary_and_backup_sources(self):
        manager.update_settings(self.db, {
            "nav_source_mode": "manual",
            "latest_nav_primary": "https://portal.amfiindia.com/spages/NAVAll.txt",
            "latest_nav_backup": "https://portal.amfiindia.com/spages/NAVAllBackup.txt",
            "historical_nav_primary": "https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?frmdt={date}",
            "historical_nav_backup": "https://portal.amfiindia.com/DownloadNAVHistoryReport_Backup.aspx?frmdt={date}",
        })
        config = manager.get_config(self.db, check_remote=False)
        self.assertEqual("manual", self.db.get_setting("nav_source_mode"))
        self.assertEqual(2, len(config["latest_nav_urls"]))
        self.assertEqual(2, len(config["historical_nav_urls"]))

    def test_remote_configuration_is_cached_and_reused(self):
        remote = manager.validate_config({
            "schema_version": 1,
            "revision": 7,
            "latest_nav_urls": ["https://portal.amfiindia.com/spages/NAVAll.txt"],
            "historical_nav_urls": [
                "https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?frmdt={date}"
            ],
        })
        with patch.object(manager, "_fetch_remote_config", return_value=remote) as fetch:
            first = manager.get_config(self.db, check_remote=True)
            second = manager.get_config(self.db, check_remote=True)
        self.assertEqual(7, first["revision"])
        self.assertEqual(first, second)
        self.assertEqual(1, fetch.call_count)

    def test_failed_remote_check_is_not_retried_before_six_hours(self):
        with patch.object(manager, "_fetch_remote_config", side_effect=RuntimeError("offline")) as fetch:
            with patch.object(manager.time, "time", return_value=1_800_000_000):
                manager.get_config(self.db, check_remote=True)
            with patch.object(manager.time, "time", return_value=1_800_000_300):
                manager.get_config(self.db, check_remote=True)
        self.assertEqual(1, fetch.call_count)

    def test_history_request_interval_is_persisted_per_date(self):
        key = "2026-12-01"
        with patch.object(manager.time, "time", return_value=1_800_000_000):
            manager.mark_history_attempt(self.db, key)
            self.assertEqual(3600, manager.history_cooldown_remaining(self.db, key))
        # A second database object with the same persisted settings sees the same limit.
        restarted_db = FakeDatabase()
        restarted_db.values.update(self.db.values)
        with patch.object(manager.time, "time", return_value=1_800_001_200):
            self.assertEqual(2400, manager.history_cooldown_remaining(restarted_db, key))

    def test_concurrent_different_date_attempts_do_not_overwrite_each_other(self):
        import threading
        keys = ("2026-12-01", "2026-12-02")
        workers = [threading.Thread(target=manager.mark_history_attempt, args=(self.db, key)) for key in keys]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        attempts = json.loads(self.db.get_setting("amfi_history_attempts"))
        self.assertEqual(set(keys), set(attempts))


class HistoryRequestRateLimitIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (ROOT / "app.py").is_file():
            raise unittest.SkipTest("Apply the update to a v1.0.2 add-on source tree to test app.py integration")

    def test_application_does_not_clear_request_timestamp_after_success(self):
        source = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertNotIn("nav_sources.clear_history_attempt", source)
        self.assertIn("nav_sources.mark_history_attempt", source)


class UploadedAmfiFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (ROOT / "app.py").is_file():
            raise unittest.SkipTest("AMFI parser fixture test runs after applying the update to the add-on tree")

    def test_uploaded_amfi_report_parses_funds_mentioned_in_refresh_error(self):
        # This is the actual report supplied during diagnosis, not synthetic data.
        try:
            import app
        except Exception as exc:  # pragma: no cover - diagnostic if app import fails
            self.fail(f"Could not import app parser: {exc}")
        fixture = Path(__file__).parent / "fixtures" / "NAVHistoryReport021226.txt"
        text = fixture.read_text(encoding="utf-8-sig")
        snapshot = app.Tracker._parse_amfi_history_text(text)
        expected = {
            "120505": 147.90,
            "125354": 137.96,
            "118285": 215.5800,
            "143783": 57.044,
            "135781": 60.269,
            "127042": 123.4065,
            "145552": 63.9546,
            "125307": 79.85,
        }
        for code, nav in expected.items():
            self.assertIn(code, snapshot)
            self.assertEqual(date(2026, 12, 1), snapshot[code][0])
            self.assertAlmostEqual(nav, snapshot[code][1], places=5)


if __name__ == "__main__":
    unittest.main()
