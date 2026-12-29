"""Проверки общего SARIF и машинного отчёта о метриках."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pyrobocop import diagnostics, sarif_export, strict_analysis
from pyrobocop.cli import main


class TestSarifExport(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.folder = self.root / "reports"
        self.source = self.root / "sample.py"
        self.source.write_text(
            "def f(x):\n    if x:\n        return None\n    return 1\n",
            encoding="utf-8",
        )

    def load(self, filename):
        return json.loads((self.folder / filename).read_text(encoding="utf-8"))

    def cli(self, *args):
        with redirect_stdout(io.StringIO()) as output:
            code = main([*args, "--report-dir", str(self.folder)])
        return code, output.getvalue()

    def test_all_analyzers_share_one_log_without_rule_collisions(self):
        reports = [
            diagnostics.Report(
                tool,
                "ok",
                profile,
                [diagnostics.Finding("R1", "warning", tool)],
            )
            for tool, profile in strict_analysis.PROFILES.items()
        ]
        diagnostics.save(reports, self.folder)
        document = self.load("report.sarif")
        self.assertEqual(document["version"], "2.1.0")
        self.assertEqual(document["$schema"], sarif_export.SCHEMA)
        self.assertEqual(len(document["runs"]), len(reports))
        for report, run in zip(reports, document["runs"]):
            self.assertEqual(run["tool"]["driver"]["name"], report.tool)
            self.assertEqual(run["tool"]["driver"]["rules"], [{"id": "R1"}])
            self.assertEqual(run["results"][0]["ruleIndex"], 0)
            self.assertEqual(run["results"][0]["message"]["text"], report.tool)
            self.assertEqual(self.load(f"{report.tool}.sarif")["runs"], [run])

    def test_locations_and_severity_are_normalized(self):
        report = diagnostics.Report(
            "example",
            "ok",
            "test",
            [
                diagnostics.Finding(
                    "Z", "HIGH", "first", "pkg/файл #?.py", 5, 3
                ),
                diagnostics.Finding("A", "medium", "second", "main.py", 3, 0),
                diagnostics.Finding("A", "low", "third", "main.py", 0, 0),
                diagnostics.Finding("A", "information", "global"),
                diagnostics.Finding(
                    "A", "custom", "external", str(self.source.resolve()), 0, 0
                ),
            ],
        )
        run = sarif_export.run(report)
        results = run["results"]
        self.assertEqual(
            run["tool"]["driver"]["rules"], [{"id": "A"}, {"id": "Z"}]
        )
        self.assertEqual(
            [item["ruleIndex"] for item in results], [1, 0, 0, 0, 0]
        )
        self.assertEqual(
            [item["level"] for item in results],
            ["error", "warning", "note", "note", "warning"],
        )
        self.assertEqual(results[0]["properties"]["originalSeverity"], "HIGH")
        physical = [
            item["locations"][0]["physicalLocation"]
            for item in results
            if "locations" in item
        ]
        self.assertEqual(
            physical[0],
            {
                "artifactLocation": {
                    "uri": "pkg/%D1%84%D0%B0%D0%B9%D0%BB%20%23%3F.py"
                },
                "region": {"startLine": 5, "startColumn": 3},
            },
        )
        self.assertEqual(physical[1]["region"], {"startLine": 3})
        self.assertNotIn("region", physical[2])
        self.assertNotIn("locations", results[3])
        self.assertEqual(
            physical[3]["artifactLocation"]["uri"],
            self.source.resolve().as_uri(),
        )

    def test_empty_failed_partial_and_skipped_runs_are_distinct(self):
        reports = [
            diagnostics.Report("clean", "ok", "test"),
            diagnostics.Report(
                "missing", "unavailable", "test", detail="not installed"
            ),
            diagnostics.Report("config", "not_configured", "test"),
            diagnostics.Report(
                "partial",
                "error",
                "test",
                [diagnostics.Finding("E", "error", "found")],
            ),
            diagnostics.Report("skipped", "not_applicable", "test"),
        ]
        clean, missing, config, partial, skipped = sarif_export.document(
            reports
        )["runs"]
        self.assertEqual(clean["results"], [])
        self.assertTrue(clean["invocations"][0]["executionSuccessful"])
        for run in (missing, config, partial):
            self.assertFalse(run["invocations"][0]["executionSuccessful"])
            self.assertTrue(
                run["invocations"][0]["toolExecutionNotifications"]
            )
        self.assertEqual(missing["results"], [])
        self.assertEqual(len(partial["results"]), 1)
        self.assertNotIn("invocations", skipped)
        self.assertEqual(skipped["properties"]["status"], "not_applicable")

    def test_original_codeql_sarif_is_preserved(self):
        native = {
            "version": "2.1.0",
            "runs": [
                {
                    "tool": {"driver": {"name": "CodeQL"}},
                    "results": [
                        {"message": {"text": "flow"}, "codeFlows": []}
                    ],
                }
            ],
        }
        report = diagnostics.Report(
            "codeql",
            "ok",
            "test",
            [diagnostics.Finding("py/flow", "warning", "flow")],
            native=native,
        )
        diagnostics.save([report], self.folder)
        self.assertEqual(self.load("codeql.sarif"), native)
        self.assertEqual(self.load("codeql.raw.json"), native)
        self.assertEqual(
            self.load("report.sarif")["runs"][0]["results"][0]["ruleId"],
            "py/flow",
        )

    def test_codeql_inherits_rule_severity_and_column_kind(self):
        native = {
            "runs": [
                {
                    "columnKind": "utf16CodeUnits",
                    "tool": {
                        "driver": {
                            "name": "CodeQL",
                            "rules": [
                                {
                                    "id": "py/flow",
                                    "defaultConfiguration": {"level": "error"},
                                }
                            ],
                        }
                    },
                    "results": [{"ruleIndex": 0, "message": {"text": "flow"}}],
                }
            ]
        }
        findings = diagnostics.sarif(native, self.root)
        self.assertEqual(findings[0].rule, "py/flow")
        self.assertEqual(findings[0].severity, "error")
        run = sarif_export.run(
            diagnostics.Report("codeql", "ok", "test", findings, native=native)
        )
        self.assertEqual(run["columnKind"], "utf16CodeUnits")
        self.assertEqual(run["results"][0]["level"], "error")

    def test_unknown_column_units_do_not_create_false_unicode_coordinates(
        self,
    ):
        self.source.write_text('x = "😀"; import os\n', encoding="utf-8")
        findings = [
            diagnostics.Finding(
                "F401", "warning", "unused", "sample.py", 1, 20
            )
        ]
        run = sarif_export.run(
            diagnostics.Report(
                "flake8", "ok", "test", findings, root=self.root
            )
        )
        result = run["results"][0]
        self.assertEqual(run["columnKind"], "unicodeCodePoints")
        self.assertEqual(
            result["locations"][0]["physicalLocation"]["region"],
            {"startLine": 1},
        )
        self.assertEqual(result["properties"]["originalColumn"], 20)
        self.source.write_text("import os\n", encoding="utf-8")
        findings = [
            diagnostics.Finding("F401", "warning", "unused", "sample.py", 1, 8)
        ]
        run = sarif_export.run(
            diagnostics.Report(
                "flake8", "ok", "test", findings, root=self.root
            )
        )
        self.assertEqual(
            run["results"][0]["locations"][0]["physicalLocation"]["region"][
                "startColumn"
            ],
            8,
        )
        run = sarif_export.run(
            diagnostics.Report(
                "pyright", "ok", "test", findings, root=self.root
            )
        )
        self.assertEqual(run["columnKind"], "utf16CodeUnits")

    def test_metrics_and_analyzers_are_exported_together(self):
        ruff = diagnostics.Report(
            "ruff",
            "ok",
            "test",
            [
                diagnostics.Finding(
                    "F401", "warning", "unused", "sample.py", 1, 1
                ),
            ],
        )
        with patch("pyrobocop.strict_analysis.analyze", return_value=ruff):
            status, output = self.cli(
                str(self.source),
                "--cyclomatic",
                "--max-cyclomatic",
                "1",
                "--none-count",
                "--halstead",
                "--coverage",
                "--ruff",
            )
        self.assertEqual(status, 0)
        self.assertIn("предупреждений 3", output)
        metrics_run, ruff_run = self.load("report.sarif")["runs"]
        self.assertEqual(ruff_run["tool"]["driver"]["name"], "ruff")
        self.assertEqual(metrics_run["tool"]["driver"]["name"], "pyrobocop")
        findings = {item["ruleId"]: item for item in metrics_run["results"]}
        self.assertEqual(
            set(findings), {"metric.cyclomatic", "metric.none_count"}
        )
        complexity = findings["metric.cyclomatic"]
        self.assertEqual(complexity["properties"]["value"], 2)
        self.assertEqual(complexity["properties"]["threshold"], 1)
        self.assertEqual(
            complexity["locations"][0]["physicalLocation"]["region"],
            {"startLine": 1},
        )
        self.assertNotIn(
            "region",
            findings["metric.none_count"]["locations"][0]["physicalLocation"],
        )
        metrics = self.load("metrics.json")
        values = metrics["files"][0]["metrics"]
        self.assertEqual(
            values["cyclomatic"], [{"name": "f", "line": 1, "value": 2}]
        )
        self.assertEqual(values["none_count"]["count"], 1)
        self.assertIsInstance(values["halstead"]["volume"], (int, float))
        self.assertIsNone(values["coverage"])
        self.assertIsNone(metrics["project"]["coverage_total"])

    def test_threshold_equality_and_config_override(self):
        (self.root / "pyrobocop.toml").write_text(
            "[thresholds]\nmax_cyclomatic=1\n"
        )
        status, _ = self.cli(
            str(self.source), "--cyclomatic", "--max-cyclomatic", "2"
        )
        self.assertEqual(status, 0)
        self.assertEqual(self.load("report.sarif")["runs"][0]["results"], [])
        self.assertEqual(
            self.load("metrics.json")["thresholds"]["max_cyclomatic"], 2
        )

    def test_partial_source_failure_keeps_successful_metrics(self):
        (self.root / "broken.py").write_text(
            "def invalid:\n", encoding="utf-8"
        )
        status, _ = self.cli(str(self.root), "--none-count")
        self.assertEqual(status, 2)
        run = self.load("report.sarif")["runs"][0]
        self.assertFalse(run["invocations"][0]["executionSuccessful"])
        self.assertIn("broken.py", run["properties"]["detail"])
        self.assertEqual(len(run["results"]), 1)
        self.assertEqual(
            [item["status"] for item in self.load("metrics.json")["files"]],
            ["error", "ok"],
        )

    def test_style_diagnostics_have_same_count_as_console(self):
        styled = {
            self.source: {
                "formatted": False,
                "violations": [
                    {
                        "code": "E501",
                        "message": "line too long",
                        "location": {"row": 2, "column": 5},
                    },
                ],
            }
        }
        with patch("pyrobocop.external_tools.style", return_value=styled):
            status, output = self.cli(str(self.source), "--style")
        self.assertEqual(status, 0)
        self.assertIn("предупреждений 2", output)
        results = self.load("report.sarif")["runs"][0]["results"]
        self.assertEqual(
            [item["ruleId"] for item in results],
            ["style.format", "style.E501"],
        )
        self.assertEqual(
            results[1]["locations"][0]["physicalLocation"]["region"],
            {"startLine": 2, "startColumn": 5},
        )

    def test_report_write_error_fails_run(self):
        self.folder.write_text("not a directory", encoding="utf-8")
        status, output = self.cli(str(self.source), "--none-count")
        self.assertEqual(status, 2)
        self.assertIn("ОШИБКА сохранения отчётов", output)
