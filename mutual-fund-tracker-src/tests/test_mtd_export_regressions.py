"""Static regression checks for the MTD aggregation and PNG export fixes."""
from pathlib import Path
import unittest

ADDON_ROOT = Path(__file__).resolve().parents[1]


class MtdAndPngSourceRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app_js = ADDON_ROOT / "www" / "app.js"
        if not app_js.is_file():
            raise unittest.SkipTest("Apply the update to a v1.0.2 add-on source tree to test deployed app.js")
        cls.js = app_js.read_text(encoding="utf-8")

    def test_png_date_is_derived_from_exported_rows(self):
        marker = "function exportPortfolioPng(){"
        end_marker = "window.exportPortfolioPng=exportPortfolioPng;"
        self.assertIn(marker, self.js)
        self.assertIn(end_marker, self.js)
        body = self.js.split(marker, 1)[1].split(end_marker, 1)[0]
        self.assertIn(
            "const navDate=rows.reduce((min,r)=>r.nav_date&&(min==null||r.nav_date<min)?r.nav_date:min,null);",
            body,
        )
        self.assertNotIn("appSettings.nav_date", body)

    def test_filtered_month_total_propagates_missing_or_misaligned_benchmarks(self):
        start = self.js.index("function aggregateRows(rows){")
        end = self.js.index("function updateFundFilterUi(){", start)
        body = self.js[start:end]
        self.assertIn("if(r?.month_change==null)monthIncomplete=true;", body)
        self.assertIn("const monthAlignmentKey=`${r?.nav_date||''}|${r?.month_nav_date||''}`;", body)
        self.assertIn("if(monthAlignment!==null&&monthAlignment!==monthAlignmentKey)monthIncomplete=true;", body)
        self.assertIn("if(monthIncomplete)total.month_change=null;", body)
        self.assertIn("total.month_pct=monthIncomplete?null:", body)


if __name__ == "__main__":
    unittest.main()
