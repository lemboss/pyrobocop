"""Регрессии строгой совместимой политики и безопасной группировки."""

import ast
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pyrobocop import (
    diagnostics,
    none_analysis,
    policy,
    pythonic_extractor,
    reconciliation,
)
from pyrobocop.cli import main, parser, literals
from pyrobocop.strict_analysis import analyze


class TestReconciliation(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.file = self.root / "sample.py"
        self.file.write_text("import foo, bar\n", encoding="utf-8")

    def report(self, tool, *findings, status="ok"):
        return diagnostics.Report(
            tool, status, "test", list(findings), root=self.root
        )

    def finding(
        self,
        rule,
        severity="warning",
        message="problem",
        line=1,
        column=1,
        properties=None,
    ):
        return diagnostics.Finding(
            rule,
            severity,
            message,
            self.file.name,
            line,
            column,
            properties or {},
        )

    def resolve(self, *reports):
        return reconciliation.resolve(reports)

    def test_strictest_limit_and_maximum_severity_retained_with_evidence(self):
        ruff = self.report(
            "ruff",
            self.finding(
                "E501", "error", "Line too long (100 > 88)", column=89
            ),
        )
        flake8 = self.report(
            "flake8",
            self.finding(
                "E501",
                "warning",
                "line too long (100 > 79 characters)",
                column=80,
            ),
        )
        metric = self.report(
            "pyrobocop",
            self.finding(
                "style.E501", "warning", "Line too long (100 > 79)", column=80
            ),
        )
        result = self.resolve(ruff, flake8, metric)
        self.assertEqual(result.summary()["warning_count"], 1)
        self.assertEqual(result.summary()["duplicate_warning_count"], 2)
        finding = result.report.findings[0]
        self.assertEqual(finding.rule, "quality.line_length")
        self.assertEqual(finding.severity, "error")
        self.assertIn("> 79", finding.message)
        self.assertEqual(len(finding.properties["evidence"]), 3)
        self.assertEqual(ruff.findings[0].severity, "error")
        self.assertEqual(ruff.findings[0].rule, "E501")

    def test_different_complexity_algorithms_are_grouped_but_disagreement_visible(
        self,
    ):
        result = self.resolve(
            self.report(
                "ruff",
                self.finding(
                    "C901",
                    "error",
                    "`task` is too complex (17 > 10)",
                    column=5,
                ),
            ),
            self.report(
                "flake8",
                self.finding("C901", message="'task' is too complex (19)"),
                self.finding("R701", message="'task' is too complex (18)"),
            ),
            self.report(
                "pyrobocop",
                self.finding(
                    "metric.cyclomatic",
                    properties={
                        "value": 18,
                        "threshold": 10,
                        "limitKind": "max",
                        "symbol": "task",
                    },
                ),
            ),
        )
        self.assertEqual(result.summary()["warning_count"], 1)
        self.assertEqual(result.summary()["measurement_disagreement_count"], 1)
        finding = result.report.findings[0]
        self.assertTrue(finding.properties["measurementDisagreement"])
        self.assertEqual(
            {m["value"] for m in finding.properties["measurements"]},
            {17, 18, 19},
        )

    def test_shared_id_from_unrelated_analyzers_is_not_a_duplicate(self):
        result = self.resolve(
            self.report("semgrep", self.finding("F401")),
            self.report("ruff", self.finding("F401")),
            self.report("flake8", self.finding("F401")),
        )
        self.assertEqual(result.summary()["warning_count"], 2)

    def test_distinct_columns_and_ambiguous_multiplicity_are_not_merged(self):
        result = self.resolve(
            self.report(
                "ruff",
                self.finding("F401", column=8),
                self.finding("F401", column=13),
            ),
            self.report(
                "flake8",
                self.finding("F401", column=8),
                self.finding("F401", column=8),
            ),
        )
        self.assertEqual(result.summary()["warning_count"], 4)

    def test_unicode_unknown_columns_are_not_treated_as_equal(self):
        self.file.write_text("имя = 1; import foo\n", encoding="utf-8")
        result = self.resolve(
            self.report("ruff", self.finding("F401", column=17)),
            self.report("flake8", self.finding("F401", column=17)),
        )
        self.assertEqual(result.summary()["warning_count"], 2)
        flake = next(
            f
            for f in result.report.findings
            if f.properties["sources"] == ["flake8"]
        )
        self.assertEqual(flake.column, 0)

    def test_diagnostic_at_another_line_is_never_merged(self):
        result = self.resolve(
            self.report("ruff", self.finding("E501", line=1)),
            self.report("flake8", self.finding("E501", line=2)),
        )
        self.assertEqual(result.summary()["warning_count"], 2)

    def test_for_else_without_break_is_contested_and_raw_is_unchanged(self):
        source = "for x in values:\n    print(x)\nelse:\n    print('done')\n"
        perfumes = pythonic_extractor.extract(source, self.file.name)
        original = self.report("pythonic_extractor", *perfumes)
        ruff = self.report("ruff", self.finding("PLW0120", line=3, column=1))
        result = self.resolve(original, ruff)
        self.assertEqual(result.summary()["raw_perfume_count"], 1)
        self.assertEqual(result.summary()["perfume_count"], 0)
        self.assertEqual(result.summary()["contested_perfume_count"], 1)
        self.assertEqual(result.summary()["warning_count"], 1)
        contested = next(
            f
            for f in result.report.findings
            if f.properties.get("category") == "contested_perfume"
        )
        self.assertEqual(
            contested.properties["conflictingEvidence"][0]["rule"], "PLW0120"
        )
        self.assertTrue(original.findings[0].is_perfume)
        self.assertEqual(
            self.resolve(original).summary()["contested_perfume_count"], 1
        )

    def test_for_else_with_own_break_not_contested_by_unrelated_loop(self):
        source = "for x in values:\n    if x:\n        break\nelse:\n    print('done')\n"
        original = self.report(
            "pythonic_extractor",
            *pythonic_extractor.extract(source, self.file.name),
        )
        result = self.resolve(
            original, self.report("ruff", self.finding("PLW0120", line=10))
        )
        self.assertEqual(result.summary()["contested_perfume_count"], 0)
        self.assertTrue(
            next(
                f for f in result.report.findings if f.rule.endswith("PE009")
            ).is_perfume
        )

    def test_nested_loop_break_does_not_make_outer_look_good(self):
        source = "for x in values:\n    for y in x:\n        break\nelse:\n    print('done')\n"
        original = self.report(
            "pythonic_extractor",
            *pythonic_extractor.extract(source, self.file.name),
        )
        self.assertEqual(
            self.resolve(original).summary()["contested_perfume_count"], 1
        )

    def test_comprehension_is_contested_only_at_same_position(self):
        source = "x = [x for x in xs]; y = [y + 1 for y in ys]\n"
        original = self.report(
            "pythonic_extractor",
            *pythonic_extractor.extract(source, self.file.name),
        )
        result = self.resolve(
            original, self.report("ruff", self.finding("C416", column=5))
        )
        self.assertEqual(result.summary()["contested_perfume_count"], 1)
        self.assertEqual(result.summary()["perfume_count"], 1)

    def test_excluded_rule_from_old_report_is_not_counted_as_a_duplicate(self):
        result = self.resolve(
            self.report("ruff", self.finding("D203"), self.finding("D211"))
        )
        summary = result.summary()
        self.assertEqual(
            (summary["raw_warning_count"], summary["warning_count"]), (2, 1)
        )
        self.assertEqual(summary["excluded_warning_count"], 1)
        self.assertEqual(summary["duplicate_warning_count"], 0)

    def test_contextual_flake8_exceptions_do_not_disable_entire_rules(self):
        source = (
            "def f(data, start, end):\n"
            "    return data[start + 1 : end + 1]\n"
            "\n\n"
            "def stub(): ...\n"
            "\n\n"
            "class Stub: ...\n"
            "\n\n"
            "def bad(): return 1\n"
            "x = {1 : 2}\n"
        )
        self.file.write_text(source, encoding="utf-8")
        options = parser().parse_args([str(self.file)])
        report = analyze("flake8", [self.file], self.file, options)
        self.assertEqual(report.status, "ok")
        result = self.resolve(report)
        excluded = [
            f
            for f in result.report.findings
            if f.properties.get("category") == "policy_excluded"
        ]
        self.assertEqual({f.line for f in excluded}, {2, 5, 8})
        retained = [f for f in result.report.findings if f.kind == "fail"]
        self.assertTrue(
            any(f.line == 11 and f.rule.endswith("E704") for f in retained)
        )
        self.assertTrue(
            any(f.line == 12 and f.rule.endswith("E203") for f in retained)
        )

    def test_unavailable_never_counts_as_success(self):
        result = self.resolve(
            self.report("ruff", self.finding("E501")),
            self.report("bandit", status="unavailable"),
        )
        self.assertEqual(result.report.status, "error")
        self.assertEqual(result.summary()["incomplete_count"], 1)
        self.assertEqual(result.summary()["warning_count"], 1)

    def test_unified_report_preserves_incomplete_reason(self):
        report = diagnostics.Report(
            "debtmap", "error", "strict", detail="Не прочитан sample.py"
        )
        result = reconciliation.resolve([report])
        self.assertIn("debtmap: Не прочитан sample.py", result.report.detail)

    def test_none_annotations_returns_and_guards_are_observed_but_risk_remains(
        self,
    ):
        source = (
            "def execute(x: int | None) -> None:\n"
            "    if x is None:\n"
            "        return None\n"
            "    value = None\n"
        )
        found = none_analysis.find(
            source, ast.parse(source), self.file, self.root
        )
        result = literals(found, 0)
        self.assertEqual(result.value["count"], 1)
        self.assertEqual(result.value["total_count"], 6)
        self.assertEqual(len(result.findings), 1)
        self.assertEqual(
            {v["exemption"] for v in found},
            {"", "type_annotation", "declared_void", "identity_check"},
        )

    def test_void_annotation_does_not_exempt_nested_untyped_function(self):
        source = (
            "def outer() -> None:\n    def inner():\n        return None\n"
        )
        found = none_analysis.find(
            source, ast.parse(source), self.file, self.root
        )
        self.assertEqual(literals(found, 0).value["count"], 1)

    def test_real_tools_strict_compatible_and_all_exports(self):
        self.file.write_text(
            'class Example:\n    """Summary.\n\n    Details.\n    """\n\n'
            "def run(values: list[int]) -> None:\n"
            "    for x in values:\n        print(x)\n    else:\n        print('done')\n"
            "    items = [x for x in values]\n"
            "    result = (\n        1\n        + 2\n    )\n"
            "    # " + "a " * 44 + "\n",
            encoding="utf-8",
        )
        folder = self.root / "reports"
        with redirect_stdout(io.StringIO()) as output:
            code = main(
                [
                    str(self.file),
                    "--ruff",
                    "--flake8",
                    "--pythonic-extractor",
                    "--none-count",
                    "--max-cyclomatic",
                    "1",
                    "--report-dir",
                    str(folder),
                ]
            )
        self.assertEqual(code, 0, output.getvalue())
        unified = json.loads((folder / "unified.json").read_text())
        self.assertEqual(unified["policy"]["name"], policy.NAME)
        self.assertEqual(unified["policy"]["thresholds"]["max_cyclomatic"], 1)
        self.assertEqual(unified["summary"]["contested_perfume_count"], 2)
        self.assertGreaterEqual(
            unified["summary"]["duplicate_warning_count"], 1
        )
        ruff = json.loads((folder / "ruff.json").read_text())
        flake8 = json.loads((folder / "flake8.json").read_text())
        self.assertFalse({"D203", "D213", "COM819"} & set(ruff["by_rule"]))
        self.assertNotIn("W503", flake8["by_rule"])
        self.assertNotIn("incompatible", ruff["detail"])
        self.assertIn("E501", ruff["by_rule"])
        self.assertIn("E501", flake8["by_rule"])
        raw = json.loads((folder / "report.sarif").read_text())
        self.assertEqual(len(raw["runs"]), 4)
        resolved = json.loads((folder / "unified.sarif").read_text())
        self.assertEqual(len(resolved["runs"]), 1)
        results = resolved["runs"][0]["results"]
        self.assertTrue(
            any(
                f["properties"].get("category") == "contested_perfume"
                and f["kind"] == "informational"
                and f["level"] == "none"
                for f in results
            )
        )
        self.assertIn("conflict_reason", (folder / "unified.csv").read_text())
        self.assertIn("Единый отчёт", (folder / "report.html").read_text())

    def test_effective_thresholds_passed_to_both_complexity_linters(self):
        options = parser().parse_args(
            [
                str(self.file),
                "--max-cyclomatic",
                "3",
                "--max-annotation-depth",
                "1",
            ]
        )
        with patch("pyrobocop.strict_analysis.run") as run:
            from subprocess import CompletedProcess

            run.return_value = CompletedProcess([], 0, "[]", "")
            analyze("ruff", [self.file], self.file, options)
            args = run.call_args.args[1]
            self.assertIn("lint.mccabe.max-complexity = 3", args)
            self.assertIn("79", args)
            run.return_value = CompletedProcess([], 0, "", "")
            analyze("flake8", [self.file], self.file, options)
            args = run.call_args.args[1]
            self.assertIn("--max-complexity=3", args)
            self.assertIn("--radon-max-cc=3", args)
            self.assertIn("--max-annotations-complexity=1", args)
            self.assertIn("--ignore=W503", args)
