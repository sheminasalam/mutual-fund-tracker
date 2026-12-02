"""Static checks against the deployed monthly portfolio chart assets."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
JS_FILE = ROOT / "www" / "app.js"
CSS_FILE = ROOT / "www" / "style.css"
HTML_FILE = ROOT / "www" / "index.html"


class MonthlyChartRendererTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (JS_FILE.is_file() and CSS_FILE.is_file() and HTML_FILE.is_file()):
            raise unittest.SkipTest("Apply the update to a v1.0.2 add-on source tree to test deployed assets")
        cls.js = JS_FILE.read_text(encoding="utf-8")
        cls.css = CSS_FILE.read_text(encoding="utf-8")
        cls.html = HTML_FILE.read_text(encoding="utf-8")

    def test_negative_series_use_distinct_red_shades(self):
        self.assertIn("#dc3545", self.js)  # INR profit/loss
        self.assertIn("#f28b82", self.js)  # percentage return
        self.assertIn("const valueColor=v=>Number(v)<0?", self.js)
        self.assertIn("const returnColor=v=>Number(v)<0?", self.js)

    def test_scrollable_chart_remeasures_after_tab_becomes_visible(self):
        self.assertIn("overflow-x:auto", self.css)
        self.assertIn("touch-action:pan-x", self.css)
        self.assertIn("new ResizeObserver", self.js)
        self.assertIn("const fitPitch=(available-left-right)/months.length", self.js)
        self.assertIn("const groupPitch=Math.max(minGroupPitch,fitPitch)", self.js)
        self.assertIn("viewport.scrollLeft=Math.max(0,viewport.scrollWidth-viewport.clientWidth)", self.js)

    def test_short_period_uses_available_width_and_long_period_keeps_fixed_pitch(self):
        self.assertIn("months.length<=3?62", self.js)
        self.assertIn("((window.innerWidth||900)<=640?116:140)", self.js)
        self.assertIn("Math.max(minGroupPitch,fitPitch)", self.js)

    def test_grouped_bars_have_separate_axes_and_common_zero_baseline(self):
        self.assertIn("Monthly profit / loss (₹)", self.js)
        self.assertIn("Monthly return (%)", self.js)
        self.assertIn('class=\"monthly-zero-line\"', self.js)
        self.assertIn("const valueX=center-", self.js)
        self.assertIn("const returnX=center+", self.js)

    def test_current_portfolio_value_explains_common_valuation_cutoff(self):
        self.assertIn("latest_portfolio_value", self.js)
        self.assertIn("latest_valuation_date", self.js)
        self.assertIn("Portfolio value", self.js)
        self.assertIn("each holding uses its latest NAV on or before this date", self.js)

    def test_application_assets_use_release_cache_busting_version(self):
        self.assertIn('./style.css?v=1.0.3-fix2', self.html)
        self.assertIn('./app.js?v=1.0.3-fix2', self.html)

    def test_monthly_portfolio_chart_has_separate_controls_and_job_api(self):
        self.assertIn("let graphSelectionInitialized=false", self.js)
        self.assertIn("graphSelectionProfile!==profileKey", self.js)
        self.assertIn("const ids=graphSelectedFunds;", self.js)
        self.assertNotIn("renderPortfolioMonthlyGraph(dataset.portfolio_monthly", self.js)
        self.assertIn('id="buildMonthlyGraphBtn"', self.html)
        self.assertIn('id="monthlyGraphPeriodPicker"', self.html)
        self.assertIn("./api/portfolio/monthly/start", self.js)
        self.assertIn("./api/portfolio/monthly/status/", self.js)
        self.assertIn("Clear line selection", self.html)

    def test_web_manifest_version_and_cache_key_match_release(self):
        self.assertIn('./manifest.json?v=1.0.3-fix2', self.html)
        self.assertIn('"version": "1.0.3"', (ROOT / "www" / "manifest.json").read_text(encoding="utf-8"))

    def test_exact_labels_tooltip_and_period_tags_are_present(self):
        self.assertIn("const exactMoney=", self.js)
        self.assertIn("const exactPct=", self.js)
        self.assertIn("Opening value:", self.js)
        self.assertIn("Closing value:", self.js)
        self.assertIn("Net contributions:", self.js)
        self.assertIn("Net withdrawals:", self.js)
        self.assertIn("m.tag?", self.js)
        self.assertIn("<title>${tooltip}</title>", self.js)

    def test_unknown_cashflow_is_not_rendered_as_zero_in_tooltip(self):
        self.assertIn("m.net_contributions!=null", self.js)
        self.assertIn("Cashflow unavailable", self.js)
        self.assertIn("m.cashflow_complete===false", self.js)
        self.assertIn("m.valuation_complete===false", self.js)
        self.assertIn("Transaction cashflow incomplete", self.js)


if __name__ == "__main__":
    unittest.main()
