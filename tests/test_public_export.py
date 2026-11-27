"""Integration check: CAREER_INVENTORY points to the read-only private source."""
import hashlib
import html
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch


class PublicExportTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("CAREER_INVENTORY"), "requires Career Inventory and its virtualenv")
    def test_regeneration_preserves_source_and_public_contract(self):
        import yaml
        repo = Path(__file__).resolve().parents[1]
        source = Path(os.environ["CAREER_INVENTORY"])
        def snapshot():
            return {str(path.relative_to(source)): hashlib.sha256(path.read_bytes()).hexdigest()
                    for directory in ("inventory", "profiles", "generated")
                    for path in (source / directory).rglob("*") if path.is_file()}
        before = snapshot()
        spec = importlib.util.spec_from_file_location("public_export", repo / "scripts/import_career.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as folder:
            destination = Path(folder)
            (destination / "docs").mkdir()
            shutil.copy2(repo / "docs/public-content.json", destination / "docs/public-content.json")
            with patch.object(module, "ROOT", destination), patch("sys.argv", ["import_career.py", str(source), "--cv"]):
                module.main()
            document = yaml.safe_load((destination / ".preview/cv-audit/public-cv.yaml").read_text())
            data = document["cv"]
            selection = json.loads((repo / "docs/public-content.json").read_text())
            google_style = yaml.safe_load((source / selection["cv_style_source"]).read_text())["design"]
            for key, expected in google_style.items():
                self.assertEqual(document["design"][key], expected)
            fonts = subprocess.check_output(["pdffonts", str(destination / "assets/cv/Andrew_Williams_Academic_CV.pdf")], text=True)
            self.assertIn("TeXGyreTermes", fonts)
            self.assertNotIn("phone", data)
            self.assertNotIn("Stealth", json.dumps(data))
            sections = data["sections"]
            works = [entry for name, entries in sections.items() if name.startswith("Publications —") for entry in entries]
            self.assertEqual(len(works), 16)
            self.assertEqual(sum("RICE-M:" in entry["name"] for entry in works), 1)
            old_symposium = next(entry for entry in works if entry["date"] == "2022-11")
            self.assertIn("AAAI 2022 Fall Symposium", old_symposium["summary"])
            self.assertNotIn("(preprint)", old_symposium["summary"])
            roles = sections["Research and Professional Experience"]
            self.assertFalse(any("Co-founder" in entry["name"] for entry in roles))
            ai4gcc = next(entry for entry in works if "Tianyu Zhang∗" in entry["summary"])
            self.assertTrue(ai4gcc["summary"].startswith("Tianyu Zhang∗, **Andrew R. Williams**∗"))
            pdf = destination / "assets/cv/Andrew_Williams_Academic_CV.pdf"
            links = html.unescape(subprocess.check_output(["pdftohtml", "-i", "-stdout", str(pdf)], text=True))
            papers = json.loads((destination / "_data/publications.json").read_text())
            for paper in papers:
                self.assertIn(paper["url"], links, paper["id"] + " lacks a clickable PDF link")
            text = subprocess.check_output(["pdftotext", str(pdf), "-"], text=True)
            self.assertTrue(all(len(page.strip()) > 300 for page in text.split("\f") if page.strip()),
                            "The PDF has a nearly empty page")
            tmlr = next(entry for entry in works if entry["name"].startswith("Beyond Naïve Prompting"))
            self.assertEqual(tmlr["date"], "2026-07")
            self.assertNotIn("(accepted)", tmlr["summary"])
            tmlr_paper = next(p for p in papers if p["id"] == "work-beyond-naive-prompting")
            self.assertEqual(tmlr_paper["appearances"][0]["display_status"], "")
            self.assertNotIn("Research Objective", sections)
            self.assertNotIn("Research Projects", sections)
            self.assertNotIn("Research Experience", sections)
            self.assertNotIn("Research Interests", sections)
            self.assertIn("Benchmark design; agent evaluation", data["headline"])
            self.assertLess(list(sections).index("Research and Professional Experience"), list(sections).index("Publications — Journals and Conferences"))
            research = sections["Research and Professional Experience"]
            ivado = next(e for e in research if "IVADO" in e["name"])
            self.assertTrue(ivado["highlights"])
            servicenow = next(e for e in research if "ServiceNow" in e["name"])
            self.assertTrue(any("Four resulting papers" in h for h in servicenow["highlights"]))
            self.assertIn("Apr 2024–Apr 2026", servicenow["summary"])
            self.assertEqual(servicenow["date"], "Apr 2024–Jul 2026")
            self.assertNotIn("Teaching and Supervision", sections)
            teaching = sections["Teaching Experience"]
            ta = next(e for e in teaching if e["name"].startswith("Teaching Assistant"))
            self.assertEqual(ta["date"], "Winter 2026")
            self.assertIn("STT 3795", ta["summary"])
            service = sections["Academic Service and Leadership"]
            self.assertEqual([e["name"] for e in service], ["Leadership and Organization", "Supervision and Mentoring", "Peer Review"])
            leadership, mentoring, reviewing = service
            mentor = next(h for h in mentoring["highlights"] if "Course Project Supervisor" in h)
            self.assertIn("COMP 767 / LING 782", mentor)
            self.assertIn("Fall 2025", mentor)
            self.assertEqual(sum("New in ML Workshop" in h for h in leadership["highlights"]), 1)
            self.assertEqual(len(reviewing["highlights"]), 7)
            self.assertTrue(reviewing["highlights"][0].startswith("**2026:** Conferences:"))
            self.assertIn("New in ML, ICML", reviewing["highlights"][1])
            self.assertIn("**2022:** Workshops: AI4ABM, ICML. Symposia:", reviewing["highlights"][4])
            self.assertNotIn("sources", reviewing)
            self.assertNotIn("notes", reviewing)
            self.assertTrue(any("AAAI Fall Climate Change Symposium" in h for h in leadership["highlights"]))
            self.assertTrue(any("Reading Group" in h for h in leadership["highlights"]))
            consultant = next(e for e in sections["Teaching Experience"] if "Technopedagogical" in e["name"])
            self.assertEqual(len(consultant["highlights"]), 3)
            project = next(e for e in research if "(AI4GCC)" in e["name"])
            self.assertEqual(project["date"], "Jan 2021–Jul 2025")
            self.assertIn("Jun 2022–Aug 2023", project["summary"])
            self.assertEqual(sum("Designed and implemented" in h for h in project["highlights"]), 1)
            self.assertIn("[AI4GCC, ICML 2025](https://proceedings.mlr.press/v267/zhang25ce.html)", project["highlights"][0])
            self.assertEqual(len(project["highlights"]), 2)
            self.assertIn("carbon border adjustment mechanisms", project["highlights"][1])
            self.assertEqual(len(research), 6)
            self.assertEqual(sum("Context is Key (CiK)" in e["name"] for e in research), 1)
            self.assertEqual(sum("Forecasting Agents" in e["name"] for e in research), 1)
            supervision = next(h for h in mentoring["highlights"] if "Thesis Advisor" in h)
            self.assertIn("Maastricht University", supervision)
            self.assertNotIn("TU Delft", supervision)
            attribution = next(e for e in works if e["name"].startswith("Random Initialization"))["summary"]
            self.assertIn("Roland Riachi∗,", attribution)
            self.assertIn("**Andrew R. Williams**∗†", attribution)
            self.assertIn("† Main advisor", attribution)
            ungava = next(e for e in sections["Additional Experience"] if "Ungava" in e["name"])
            self.assertEqual(len(ungava["highlights"]), 3)
            self.assertEqual(ungava["highlights"][0], "Supported youths with daily living activities.")
            self.assertNotIn("education program", " ".join(ungava["highlights"]))
            self.assertNotIn("educational techniques", " ".join(ungava["highlights"]))
        self.assertEqual(before, snapshot(), "Public regeneration modified private source files")


if __name__ == "__main__":
    unittest.main()
