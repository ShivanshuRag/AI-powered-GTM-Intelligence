from pathlib import Path
import tempfile
import unittest

from src.config import Settings
from src.database import GTMDatabase
from src.analyzer import analyze_demo
from src.scraper import clean_html_to_text, normalize_domain


class TestGTMIntelligence(unittest.TestCase):
    def test_normalize_domain(self):
        self.assertEqual(normalize_domain("https://www.Clay.com/pricing?utm=1"), "clay.com")
        self.assertEqual(normalize_domain("http://linear.app/"), "linear.app")
        self.assertEqual(normalize_domain("retool.com:443/about"), "retool.com")

    def test_clean_html_strips_boilerplate(self):
        raw_html = """
        <html>
          <head><title>Acme SaaS</title><meta name="description" content="B2B platform"></head>
          <body>
            <nav>Home Pricing Login</nav>
            <main><h1>Enterprise Revenue Intelligence</h1><p>Book a demo today.</p></main>
            <footer>Copyright 2026</footer>
            <script>console.log("ignore")</script>
          </body>
        </html>
        """
        cleaned = clean_html_to_text(raw_html)
        self.assertIn("Enterprise Revenue Intelligence", cleaned)
        self.assertNotIn("Copyright 2026", cleaned)
        self.assertNotIn("console.log", cleaned)

    def test_sql_scoring_view_and_cache(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test.db"
            settings = Settings(database_url="", sqlite_path=db_path, cache_ttl_days=30)
            db = GTMDatabase(settings)
            db.init_schema()

            # Insert Tier A (Linear -> 35 + 20 + 15 + 30 = 100)
            lin_res, lin_tok = analyze_demo("linear.app")
            acc1 = db.upsert_account("linear.app", lin_res.company_name, "success", ["/"])
            db.upsert_research(acc1, lin_res, "demo", lin_tok)

            # Insert Tier C (Local Bakery -> 0 + 5 + 0 + 6 = 11)
            bak_res, bak_tok = analyze_demo("freshcrustbakery.example.com")
            acc2 = db.upsert_account("freshcrustbakery.example.com", bak_res.company_name, "success", ["/"])
            db.upsert_research(acc2, bak_res, "demo", bak_tok)

            # Verify 30-day cache hit
            self.assertTrue(db.is_fresh_in_cache("linear.app", 30))
            self.assertFalse(db.is_fresh_in_cache("unknown.io", 30))

            # Verify deterministic SQL scoring & ordering
            leads = db.get_scored_leads()
            self.assertEqual(len(leads), 2)
            self.assertEqual(leads[0].domain, "linear.app")
            self.assertEqual(leads[0].icp_score, 100)
            self.assertEqual(leads[0].lead_tier, "Tier A - Immediate Outbound")

            self.assertEqual(leads[1].domain, "freshcrustbakery.example.com")
            self.assertEqual(leads[1].icp_score, 11)
            self.assertEqual(leads[1].lead_tier, "Tier C - Disqualified")
            db.close()


if __name__ == "__main__":
    unittest.main()
