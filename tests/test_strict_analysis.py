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
                def checked(args, mode=mode, **kwargs):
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

    def test_basedpyright_keeps_cycle_without_coordinates(self):
        data = {"generalDiagnostics": [{"file": str(self.source),
                "rule": "reportImportCycles", "message": "Cycle detected",
                "severity": "error"}], "summary": {"filesAnalyzed": 1}}
        with patch("pyrobocop.strict_analysis.subprocess.run", return_value=process(data, 1)):
            report = self.analyze("basedpyright")
        self.assertEqual((report.status, report.findings), ("ok", [
            diagnostics.Finding("reportImportCycles", "error", "Cycle detected",
                                "sample.py", 0, 0),
        ]))

    def test_import_linter_requires_config(self):
        (self.root / ".importlinter").write_text("[importlinter]\n", encoding="utf-8")
        with patch("pyrobocop.strict_analysis.subprocess.run") as run:
            report = self.analyze("import_linter")
        self.assertEqual(report.status, "not_configured")
        self.assertIn("--import-linter-config", report.detail)
        run.assert_not_called()

    def test_import_linter_reports_broken_contracts(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / "contracts.ini"
            config.write_text("[importlinter]\n", encoding="utf-8")
            self.options = parser().parse_args([
                str(self.root), "--import-linter", "--import-linter-config", str(config),
            ])
            self.assert_import_linter_contracts(config)

    def assert_import_linter_contracts(self, config):
        with patch("pyrobocop.strict_analysis.subprocess.run", return_value=process(
            "Layer isolation BROKEN\nContracts: 2 kept, 1 broken.\n", 1,
        )) as run:
            report = self.analyze("import_linter")
        args = run.call_args.args[0]
        self.assertIn("--no-cache", args)
        self.assertEqual(args[args.index("--config") + 1], str(config.resolve()))
        self.assertEqual(run.call_args.kwargs["cwd"], self.root)
        self.assertEqual(report.status, "ok")
        self.assertEqual(report.findings[0].message, "Layer isolation")
        self.assertEqual(report.native["broken"], 1)

    def test_tach_checks_both_contract_types(self):
        original = self.root / "tach.toml"
        original.write_text("# must not be used\n", encoding="utf-8")
        (self.root / "pyproject.toml").write_text("[project]\nname = 'sample'\n")
        (self.root / "requirements.txt").write_text("requests\n")
        (self.root / ".gitignore").write_text("ignored.py\n")
        (self.root / "domain").mkdir()
        (self.root / "domain" / "tach.domain.toml").write_text("# domain\n")
        configs = tempfile.TemporaryDirectory()
        self.addCleanup(configs.cleanup)
        self.options = parser().parse_args([str(self.root), "--tach", "--tach-config",
            str(Path(configs.name) / "custom.toml")])
        self.options.tach_config.write_text("source_roots = ['.']\n")
        snapshot = None

        def checked(args, **kwargs):
            nonlocal snapshot
            snapshot = kwargs["cwd"]
            self.assertNotEqual(snapshot, self.root)
            self.assertEqual((snapshot / "tach.toml").read_text(),
                             self.options.tach_config.read_text())
            for name in ("sample.py", "pyproject.toml", "requirements.txt", ".gitignore",
                         "domain/tach.domain.toml"):
                self.assertEqual((snapshot / name).read_bytes(), (self.root / name).read_bytes())
            if "check" in args:
                return process(f"❌ {snapshot / 'sample.py'}[L1]: forbidden dependency\n", 1)
            return process("All dependencies satisfied\n")

        with patch("pyrobocop.strict_analysis.subprocess.run", side_effect=checked) as run:
            report = self.analyze("tach")
        self.assertIn("--exact", run.call_args_list[0].args[0])
        self.assertIn("check-external", run.call_args_list[1].args[0])
        self.assertEqual(report.status, "ok")
        self.assertEqual(report.findings[0].rule, "check")
        self.assertEqual(report.findings[0].file, "sample.py")
        self.assertEqual(original.read_text(), "# must not be used\n")
        self.assertFalse(snapshot.exists())

    def test_tach_requires_explicit_config(self):
        (self.root / "tach.toml").write_text("source_roots = ['.']\n")
        with patch("pyrobocop.strict_analysis.subprocess.run") as run:
            report = self.analyze("tach")
        self.assertEqual(report.status, "not_configured")
        self.assertIn("--tach-config", report.detail)
        run.assert_not_called()

    def test_semgrep_requires_explicit_rules_and_preserves_partial_errors(self):
        (self.root / ".semgrep.yml").write_text("rules: []\n")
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

    def test_semgrep_unexpected_exit_code_explains_partial_result(self):
        self.options.semgrep_config = ["p/python"]
        with patch(
            "pyrobocop.strict_analysis.subprocess.run",
            return_value=process({"results": [], "errors": []}, 2),
        ):
            report = self.analyze("semgrep")
        self.assertIn("кодом 2 без объяснения", report.detail)

    def test_semgrep_resolves_multiple_local_configs(self):
        rules = self.root / "local-rules.yml"
        rules.write_text("rules: []\n")
        directory = self.root / "local-rules"
        directory.mkdir()
        self.options = parser().parse_args([str(self.root), "--semgrep",
            "--semgrep-config", rules.name, "--semgrep-config", str(directory)])
        with patch("pyrobocop.strict_analysis.subprocess.run", return_value=process(
            {"results": [], "errors": [], "paths": {"scanned": [str(self.source)]}},
        )) as run:
            report = self.analyze("semgrep")
        args = run.call_args.args[0]
        configs = [args[i + 1] for i, value in enumerate(args) if value == "--config"]
        self.assertEqual(configs, [str(rules), str(directory)])
        self.assertEqual(report.status, "ok")

    def test_missing_explicit_configs_are_errors_without_running_tools(self):
        missing = self.root / "missing.toml"
        self.options = parser().parse_args([str(self.root), "--import-linter-config", str(missing),
            "--tach-config", str(missing), "--semgrep-config", str(missing)])
        for tool in ("import_linter", "tach", "semgrep"):
            with self.subTest(tool=tool), patch("pyrobocop.strict_analysis.subprocess.run") as run:
                report = self.analyze(tool)
                self.assertEqual(report.status, "error")
                self.assertIn(str(missing), report.detail)
                run.assert_not_called()

    def test_cli_rejects_missing_configs_before_starting_any_checks(self):
        reports = self.root / "reports"
        configs = {"--import-linter-config", "--tach-config", "--semgrep-config"}
        cases = (
            (["--ruff", "--import-linter"], {"--import-linter-config"}),
            (["--tach"], {"--tach-config"}),
            (["--semgrep"], {"--semgrep-config"}),
            (["--all"], configs),
            (["--analyzers", "--semgrep-config", "p/python"], configs - {"--semgrep-config"}),
        )
        for flags, missing in cases:
            with self.subTest(flags=flags), patch("pyrobocop.cli.execute") as execute:
                output = io.StringIO()
                with redirect_stdout(output):
                    status = main([str(self.root), *flags, "--report-dir", str(reports)])
                self.assertEqual(status, 2)
                self.assertEqual({flag for flag in configs if flag in output.getvalue()}, missing)
                execute.assert_not_called()
                self.assertFalse(reports.exists())

    def test_cli_requires_configs_only_for_selected_analyzers(self):
        import_config = self.root / "contracts.ini"
        import_config.write_text("[importlinter]\n")
        tach_config = self.root / "architecture.toml"
        tach_config.write_text("source_roots = ['.']\n")
        flags = ["--import-linter-config", str(import_config), "--tach-config", str(tach_config),
                 "--semgrep-config", "p/python"]
        for args in ([], ["--ruff"], ["--codeql"], ["--tach", *flags[2:4]],
                     ["--all", *flags], ["--analyzers", *flags]):
            with self.subTest(args=args), patch("pyrobocop.cli.execute", return_value=0) as execute:
                self.assertEqual(main([str(self.root), *args]), 0)
                execute.assert_called_once()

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

    def test_bandit_suppresses_progress_before_json(self):
        def checked(args, **kwargs):
            return process({"results": [], "errors": []} if "-q" in args else
                           "Working... 100%\n{\"results\": [], \"errors\": []}")
        with patch("pyrobocop.strict_analysis.subprocess.run", side_effect=checked):
            report = self.analyze("bandit")
        self.assertEqual(report.status, "ok")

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

    def test_codeql_failed_invocation_reports_notification(self):
        def checked(args, **kwargs):
            if "analyze" in args:
                output = next(Path(a.split("=", 1)[1]) for a in args if a.startswith("--output="))
                output.write_text(json.dumps({"runs": [{"results": [], "invocations": [{
                    "executionSuccessful": False,
                    "toolExecutionNotifications": [{"message": {"text": "Database scan timed out"}}],
                }]}]}), encoding="utf-8")
            return process("")
        with patch("pyrobocop.strict_analysis.subprocess.run", side_effect=checked):
            report = self.analyze("codeql")
        self.assertIn("Database scan timed out", report.detail)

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

    def test_error_without_message_has_reason(self):
        with patch("pyrobocop.strict_analysis.subprocess.run", side_effect=ValueError()):
            report = self.analyze("ruff")
        self.assertIn("Исключение без описания причины", report.detail)
