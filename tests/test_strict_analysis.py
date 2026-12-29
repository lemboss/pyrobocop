"""Проверка команд, форматов, ошибок и общего отчёта строгого анализа."""

import io
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pyrobocop import diagnostics, strict_analysis
from pyrobocop.cli import ANALYZERS, main, parser, selection


def process(data, code=0, stderr=""):
    stdout = data if isinstance(data, str) else json.dumps(data)
    return subprocess.CompletedProcess([], code, stdout, stderr)


class TestStrictAnalysis(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.source = self.root / "sample.py"
        self.source.write_text("import os\n", encoding="utf-8")
        self.options = parser().parse_args([str(self.root)])
        self.options.analyzer_timeout = 5

    def analyze(self, tool):
        return strict_analysis.analyze(tool, [self.source], self.root, self.options)

    def test_select_all_passes_all_analyzers(self):
        options = parser().parse_args([str(self.root), "--all"])
        self.assertTrue(set(ANALYZERS) <= set(selection(options)))
        self.assertIn("style", selection(options))
        options = parser().parse_args([str(self.root), "--analyzers"])
        self.assertEqual(set(selection(options)), set(ANALYZERS))
        self.assertFalse(set(selection(self.options)) & set(ANALYZERS))

    def test_ruff_all_preview_includes_rule_and_file(self):
        message = {"code": "F401", "message": "unused import", "filename": str(self.source),
                   "severity": "error", "location": {"row": 1, "column": 8}}
        with patch("pyrobocop.strict_analysis.subprocess.run", return_value=process([message], 1)) as run:
            report = self.analyze("ruff")
        args = run.call_args.args[0]
        self.assertIn("ALL", args)
        self.assertIn("--preview", args)
        self.assertIn("--ignore-noqa", args)
        self.assertNotIn("--fix", args)
        self.assertEqual(report.findings[0], diagnostics.Finding(
            "F401", "error", "unused import", "sample.py", 1, 8))
        self.assertEqual(report.status, "ok")

    def test_flake8_and_wemake_profiles(self):
        for tool, code, select in (("flake8", "F401", "--select=E,F,W,C90,TAE,R"),
                                    ("wemake", "WPS110", "--select=WPS")):
            with self.subTest(tool=tool), patch(
                "pyrobocop.strict_analysis.subprocess.run",
                return_value=process(f"{self.source}\t1\t1\t{code}\tmessage\n", 1),
            ) as run:
                report = self.analyze(tool)
                args = run.call_args.args[0]
                self.assertIn(select, args)
                self.assertIn("--disable-noqa", args)
                self.assertEqual(report.findings[0].rule, code)

    def test_wemake_missing_plugin_explains_unavailability(self):
        with patch("pyrobocop.strict_analysis.subprocess.run", return_value=process(
            "required plugins were not installed!\n- missing: wemake-python-styleguide", 1,
        )):
            report = self.analyze("wemake")
        self.assertEqual(report.status, "unavailable")
        self.assertIn("wemake-python-styleguide", report.detail)

    def test_pylint_enables_builtin_rules(self):
        with patch("pyrobocop.strict_analysis.subprocess.run", return_value=process([{
            "message-id": "C0103", "type": "convention", "message": "Invalid name",
            "abspath": str(self.source), "line": 1, "column": 0,
        }], 16)) as run:
            report = self.analyze("pylint")
        self.assertIn("--enable=all", run.call_args.args[0])
        self.assertEqual(report.status, "ok")
        self.assertEqual(report.findings[0].column, 1)

    def test_mypy_strict_json_lines(self):
        message = {"file": str(self.source), "line": 1, "column": 0, "message": "Any",
                   "code": "misc", "severity": "error"}
        with patch("pyrobocop.strict_analysis.subprocess.run",
                   return_value=process(json.dumps(message) + "\n", 1)) as run:
            report = self.analyze("mypy")
        args = run.call_args.args[0]
        self.assertIn("--strict", args)
        self.assertIn("--disallow-any-expr", args)
        self.assertIn("--enable-error-code=exhaustive-match", args)
        self.assertEqual(report.status, "ok")
        self.assertEqual(report.findings[0].rule, "misc")

    def test_pyright_and_basedpyright_use_isolated_profiles(self):
        for tool, mode in (("pyright", "strict"), ("basedpyright", "all")):
            with self.subTest(tool=tool):
                def checked(args, **kwargs):
                    config = Path(args[args.index("--project") + 1])
                    settings = json.loads(config.read_text(encoding="utf-8"))
                    self.assertEqual(settings["typeCheckingMode"], mode)
                    self.assertFalse(settings["enableTypeIgnoreComments"])
                    self.assertIn(str(self.source), args)
                    return process({
                        "generalDiagnostics": [{"file": str(self.source), "rule": "reportAny",
                            "message": "Any", "severity": "error",
                            "range": {"start": {"line": 0, "character": 2}}}],
                        "summary": {"filesAnalyzed": 1},
                    }, 1)
                with patch("pyrobocop.strict_analysis.subprocess.run", side_effect=checked):
                    report = self.analyze(tool)
                self.assertEqual(report.status, "ok")
                self.assertEqual((report.findings[0].line, report.findings[0].column), (1, 3))

    def test_import_linter_requires_config(self):
        with patch("pyrobocop.strict_analysis.subprocess.run") as run:
            report = self.analyze("import_linter")
        self.assertEqual(report.status, "not_configured")
        run.assert_not_called()

    def test_import_linter_reports_broken_contracts(self):
        (self.root / ".importlinter").write_text("[importlinter]\n", encoding="utf-8")
        with patch("pyrobocop.strict_analysis.subprocess.run", return_value=process(
            "Layer isolation BROKEN\nContracts: 2 kept, 1 broken.\n", 1,
        )) as run:
            report = self.analyze("import_linter")
        self.assertIn("--no-cache", run.call_args.args[0])
        self.assertEqual(report.status, "ok")
        self.assertEqual(report.findings[0].message, "Layer isolation")
        self.assertEqual(report.native["broken"], 1)

    def test_tach_checks_both_contract_types(self):
        (self.root / "tach.toml").write_text("", encoding="utf-8")
        with patch("pyrobocop.strict_analysis.subprocess.run", side_effect=[
            process("❌ sample.py[L1]: forbidden dependency\n", 1),
            process("All dependencies satisfied\n"),
        ]) as run:
            report = self.analyze("tach")
        self.assertIn("--exact", run.call_args_list[0].args[0])
        self.assertIn("check-external", run.call_args_list[1].args[0])
        self.assertEqual(report.status, "ok")
        self.assertEqual(report.findings[0].rule, "check")

    def test_semgrep_requires_explicit_rules_and_preserves_partial_errors(self):
        self.assertEqual(self.analyze("semgrep").status, "not_configured")
        self.options.semgrep_config = ["p/python", "p/security-audit"]
        data = {"results": [{"check_id": "python.example", "path": str(self.source),
                            "start": {"line": 1, "col": 1},
                            "extra": {"severity": "WARNING", "message": "Example"}}],
                "errors": [{"message": "Analysis timeout"}],
                "paths": {"scanned": [str(self.source)]}}
        with patch("pyrobocop.strict_analysis.subprocess.run", return_value=process(data, 2)) as run:
            report = self.analyze("semgrep")
        self.assertIn("--metrics=off", run.call_args.args[0])
        self.assertEqual(run.call_args.args[0].count("--config"), 2)
        self.assertEqual(report.status, "error")
        self.assertEqual(report.findings[0].rule, "python.example")

    def test_bandit_scans_all_levels(self):
        data = {"results": [{"test_id": "B101", "issue_severity": "LOW",
                             "issue_text": "Assert", "filename": str(self.source),
                             "line_number": 1, "col_offset": 0}], "errors": []}
        with patch("pyrobocop.strict_analysis.subprocess.run", return_value=process(data, 1)) as run:
            report = self.analyze("bandit")
        self.assertIn("--severity-level=all", run.call_args.args[0])
        self.assertIn("--confidence-level=all", run.call_args.args[0])
        self.assertEqual(report.status, "ok")
        self.assertEqual(report.findings[0].rule, "B101")

    def test_codeql_uses_temporary_source_tree_and_sarif(self):
        def checked(args, **kwargs):
            if "create" in args:
                source = next(Path(a.split("=", 1)[1]) for a in args if a.startswith("--source-root="))
                self.assertNotEqual(source, self.root)
                self.assertEqual((source / "sample.py").read_text(), self.source.read_text())
                self.assertIn("--build-mode=none", args)
            else:
                self.assertIn("--format=sarifv2.1.0", args)
                output = next(Path(a.split("=", 1)[1]) for a in args if a.startswith("--output="))
                output.write_text(json.dumps({"runs": [{"results": [
                    {"ruleId": "py/test", "message": {"text": "Test"}, "level": "warning",
                     "locations": [{"physicalLocation": {
                         "artifactLocation": {"uri": "sample.py"},
                         "region": {"startLine": 1, "startColumn": 1}}}]}
                ]}]}), encoding="utf-8")
            return process("")
        with patch("pyrobocop.strict_analysis.subprocess.run", side_effect=checked) as run:
            report = self.analyze("codeql")
        self.assertEqual(run.call_count, 2)
        self.assertEqual(report.status, "ok")
        self.assertEqual(report.findings[0].file, "sample.py")

    def test_missing_tool_and_timeout_have_distinct_status(self):
        with patch("pyrobocop.strict_analysis.subprocess.run", side_effect=FileNotFoundError):
            self.assertEqual(self.analyze("ruff").status, "unavailable")
        with patch("pyrobocop.strict_analysis.subprocess.run",
                   side_effect=subprocess.TimeoutExpired("ruff", 5)):
            self.assertEqual(self.analyze("ruff").status, "error")

    def test_cli_writes_reports_and_continues_after_failure(self):
        folder = self.root / "reports"
        message = {"code": "F401", "message": "unused", "filename": str(self.source),
                   "location": {"row": 1, "column": 8}}
        with patch("pyrobocop.strict_analysis.subprocess.run", side_effect=[
            process([message], 1), FileNotFoundError, process({"results": [], "errors": []}),
        ]), redirect_stdout(io.StringIO()):
            status = main([str(self.source), "--ruff", "--pyright", "--bandit",
                           "--report-dir", str(folder)])
        self.assertEqual(status, 2)
        summary = json.loads((folder / "summary.json").read_text())
        self.assertEqual([x["status"] for x in summary], ["ok", "unavailable", "ok"])
        self.assertEqual(summary[0]["by_rule"], {"F401": 1})
        self.assertTrue((folder / "bandit.raw.json").is_file())
        self.assertTrue((folder / "findings.csv").is_file())
        self.assertTrue((folder / "report.html").is_file())

    def test_html_report_escapes_diagnostic_text(self):
        report = diagnostics.Report("ruff", "ok", "ALL", [
            diagnostics.Finding("F401", "error", "<script>alert(1)</script>", "=formula.py", 1, 1),
        ])
        folder = self.root / "reports"
        diagnostics.save([report], folder)
        html = (folder / "report.html").read_text(encoding="utf-8")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("'=formula.py", (folder / "findings.csv").read_text(encoding="utf-8-sig"))

    def test_malformed_json_is_an_error_not_an_exception(self):
        with patch("pyrobocop.strict_analysis.subprocess.run", return_value=process("{broken", 0)):
            self.assertEqual(self.analyze("ruff").status, "error")
