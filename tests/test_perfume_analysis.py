"""Проверки локальных идиом, адаптера Debtmap и позитивных отчётов."""

import io
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pyrobocop import diagnostics, pythonic_extractor, sarif_export, strict_analysis
from pyrobocop.cli import main, parser, selection


class TestPerfumeAnalysis(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "sample.py"
        self.source.write_text("x = [i for i in range(3)]\n", encoding="utf-8")
        self.options = parser().parse_args([str(self.root)])

    def analyze(self, tool):
        return strict_analysis.analyze(tool, [self.source], self.root, self.options)

    def test_all_nine_idioms_with_conservative_conditions(self):
        text = (
            "a, b = 1, 2\n"
            "g(*args)\n"
            "x = [i for i in seq]\n"
            "y = {i: i for i in seq}\n"
            "z = {i for i in seq}\n"
            "if x and not y: pass\n"
            "if 1 < a < 3: pass\n"
            "for k, v in seq: pass\n"
            "else: pass\n"
            "if True: pass\n"
            "if x is None: pass\n"
            "g(**kwargs)\n"
            "for k in seq: pass\n"
        )
        matches = pythonic_extractor.extract(text, "sample.py")
        self.assertEqual([item.rule for item in matches],
                         [f"pythonic.PE{i:03}" for i in range(1, 10)])
        self.assertTrue(all(item.is_perfume for item in matches))
        self.assertTrue(all(item.kind == "informational" for item in matches))

    def test_coordinates_are_unicode_code_points(self):
        result = pythonic_extractor.extract("имя = 1; x = [i for i in seq]\n", "sample.py")[0]
        self.assertEqual((result.line, result.column), (1, 14))

    def test_cli_registers_both_tools(self):
        for flag in ("--all", "--analyzers"):
            chosen = selection(parser().parse_args([str(self.root), flag]))
            self.assertIn("debtmap", chosen)
            self.assertIn("pythonic_extractor", chosen)
        self.assertEqual(selection(parser().parse_args([
            str(self.root), "--debtmap", "--pythonic-extractor"
        ])), ["debtmap", "pythonic_extractor"])

    def test_local_cli_reports_perfumes_not_warnings(self):
        output = io.StringIO()
        folder = self.root / "reports"
        with redirect_stdout(output):
            status = main([str(self.root), "--pythonic-extractor", "--report-dir", str(folder)])
        self.assertEqual(status, 0)
        self.assertIn("предупреждений 0", output.getvalue())
        self.assertIn("Code Perfumes: 1", output.getvalue())
        summary = json.loads((folder / "summary.json").read_text())[0]
        self.assertEqual((summary["warning_count"], summary["perfume_count"]), (0, 1))
        sarif = json.loads((folder / "report.sarif").read_text())
        run = sarif["runs"][0]
        self.assertEqual(run["columnKind"], "unicodeCodePoints")
        finding = run["results"][0]
        self.assertEqual((finding["kind"], finding["level"]), ("informational", "none"))
        self.assertEqual(finding["properties"]["category"], "code_perfume")
        self.assertIn("class=\"perfume\"", (folder / "report.html").read_text())
        self.assertIn("informational,code_perfume", (folder / "findings.csv").read_text())
        native = json.loads((folder / "pythonic_extractor.raw.json").read_text())
        self.assertEqual(len(native["rules"]), 9)
        self.assertEqual(native["files"][0]["by_rule"]["pythonic.PE001"], 0)

    def debtmap_data(self, complete=True):
        return {
            "format_version": "4.0", "metadata": {"debtmap_version": "0.22.0"},
            "receipt": {"scope": {"status": "complete" if complete else "partial",
                                  "analyzed_files": int(complete), "failed_files": int(not complete),
                                  "omitted_by_limit": 0}},
            "summary": {"total_items": 1},
            "items": [{
                "type": "Function", "score": 25, "priority": "medium", "category": "CodeQuality",
                "location": {"file": "sample.py", "line": 1, "function": "sample"},
                "debt_type": {"ComplexityHotspot": {"cyclomatic": 5}}, "metrics": {},
                "pattern_type": "validation", "pattern_confidence": 0.8,
            }],
        }

    def mocked_debtmap(self, data):
        def fake_run(args, **kwargs):
            cwd = kwargs["cwd"]
            self.assertNotEqual(cwd, self.root)
            self.assertEqual((cwd / "sample.py").read_text(), self.source.read_text())
            self.assertEqual(sorted(p.name for p in cwd.iterdir()), ["sample.py"])
            self.assertIn("--no-tui", args)
            self.assertEqual(args[args.index("--languages") + 1], "python")
            self.assertEqual(args[args.index("--min-priority") + 1], "low")
            self.assertEqual(args[args.index("--min-score") + 1], "0")
            output = Path(args[args.index("--output") + 1])
            output.write_text(json.dumps(data), encoding="utf-8")
            return subprocess.CompletedProcess(args, 0, "", "")
        return fake_run

    def test_debtmap_normalizes_native_findings_and_pattern_observations(self):
        data = self.debtmap_data()
        with patch("pyrobocop.strict_analysis.subprocess.run", side_effect=self.mocked_debtmap(data)):
            report = self.analyze("debtmap")
        self.assertEqual(report.status, "ok")
        self.assertEqual(report.native, data)
        self.assertEqual(report.findings[0].rule, "debtmap.ComplexityHotspot")
        self.assertEqual(report.findings[0].file, "sample.py")
        self.assertEqual(report.findings[0].properties["score"], 25)
        summary = report.summary()
        self.assertEqual((summary["warning_count"], summary["perfume_count"],
                          summary["observation_count"]), (1, 0, 1))
        self.assertEqual(report.findings[1].properties["pattern_confidence"], 0.8)

    def test_debtmap_partial_result_and_unsupported_schema(self):
        for data in (self.debtmap_data(False), {"format_version": "1.0", "items": []}):
            with self.subTest(data=data), patch(
                "pyrobocop.strict_analysis.subprocess.run", side_effect=self.mocked_debtmap(data)
            ):
                report = self.analyze("debtmap")
                self.assertEqual(report.status, "error")
                self.assertEqual(report.native, data)
                self.assertEqual(len(report.findings), 2 if "receipt" in data else 0)

    def test_debtmap_missing_binary(self):
        with patch("pyrobocop.strict_analysis.subprocess.run", side_effect=FileNotFoundError):
            report = self.analyze("debtmap")
        self.assertEqual(report.status, "unavailable")

    def test_imported_sarif_non_fail_is_not_a_warning(self):
        source = {"runs": [{"results": [
            {"ruleId": "test", "kind": "pass", "message": {"text": "OK"}},
        ]}]}
        report = diagnostics.Report("codeql", "ok", "test", diagnostics.sarif(source, self.root))
        self.assertEqual(report.summary()["warning_count"], 0)
        self.assertEqual(report.summary()["observation_count"], 1)
        result = sarif_export.document([report])["runs"][0]["results"][0]
        self.assertEqual((result["kind"], result["level"]), ("pass", "none"))

    def test_debtmap_rejects_location_outside_snapshot(self):
        data = self.debtmap_data()
        data["items"][0]["location"]["file"] = "../other.py"
        with patch("pyrobocop.strict_analysis.subprocess.run", side_effect=self.mocked_debtmap(data)):
            report = self.analyze("debtmap")
        self.assertEqual(report.status, "error")
        self.assertFalse(report.findings)
