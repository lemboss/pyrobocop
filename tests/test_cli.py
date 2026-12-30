"""Проверки текстового интерфейса командной строки."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pyrobocop.cli import main, parser, selection

try:
    from hamcrest import assert_that, equal_to
except ImportError:
    from tests.matchers import assert_that, equal_to


class TestCli(unittest.TestCase):
    """Проверяет выбор метрик и результат запуска."""

    def test_coverage_below_one_hundred_percent_creates_project_finding(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "sample.py").write_text("value = 7\n", encoding="utf-8")
            (root / "coverage.json").write_text(
                json.dumps({"files": {"sample.py": {"summary": {
                    "covered_lines": 3, "num_statements": 4,
                }}}}),
                encoding="utf-8",
            )
            with redirect_stdout(io.StringIO()):
                main([
                    str(root), "--coverage", "--coverage-report",
                    str(root / "coverage.json"), "--report-dir",
                    str(root / "reports"),
                ])
            data = json.loads(
                (root / "reports" / "pyrobocop.json").read_text(encoding="utf-8")
            )
            assert_that(
                data["findings"][0]["properties"]["threshold"], equal_to(100)
            )

    def test_project_lines_uses_ccloc_for_python_sources(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "sample.py").write_text(
                "value = 7\n\n# note\n", encoding="utf-8"
            )
            with redirect_stdout(io.StringIO()):
                main([
                    str(root), "--project-lines", "--report-dir",
                    str(root / "reports"),
                ])
            data = json.loads(
                (root / "reports" / "metrics.json").read_text(encoding="utf-8")
            )
            assert_that(
                data["project"]["project_lines"],
                equal_to({
                    "files": 1, "lines": 3, "blank": 1,
                    "code": 1, "comment": 1,
                }),
            )

    def test_all_selects_coverage_and_project_lines(self):
        chosen = selection(parser().parse_args(["sample.py", "--all"]))
        assert_that({"coverage", "project_lines"} <= set(chosen), equal_to(True))

    def test_rounded_one_hundred_percent_still_creates_finding(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "sample.py").write_text("value = 7\n", encoding="utf-8")
            (root / "coverage.json").write_text(
                json.dumps({"files": {"sample.py": {"summary": {
                    "covered_lines": 99999, "num_statements": 100000,
                }}}}),
                encoding="utf-8",
            )
            with redirect_stdout(io.StringIO()):
                main([
                    str(root), "--coverage", "--coverage-report",
                    str(root / "coverage.json"), "--report-dir",
                    str(root / "reports"),
                ])
            data = json.loads(
                (root / "reports" / "pyrobocop.json").read_text(encoding="utf-8")
            )
            assert_that(data["findings"][0]["rule"], equal_to("metric.coverage"))

    def test_coverage_reads_existing_report(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = 7\n", encoding="utf-8")
            report = Path(folder) / "coverage.json"
            report.write_text(
                json.dumps(
                    {
                        "files": {
                            "sample.py": {
                                "summary": {
                                    "covered_lines": 3,
                                    "num_statements": 4,
                                    "covered_branches": 1,
                                    "num_branches": 2,
                                }
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            output = io.StringIO()
            with redirect_stdout(output):
                main(
                    [str(path), "--coverage", "--coverage-report", str(report)]
                )
            assert_that(
                "coverage: lines=75.00% branches=50.00%" in output.getvalue(),
                equal_to(True),
            )

    def test_missing_coverage_report_has_no_data(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = 7\n", encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                main([str(path), "--coverage"])
            assert_that(
                "coverage = нет данных" in output.getvalue(), equal_to(True)
            )

    def test_coverage_prints_project_total(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("first.py", "second.py"):
                (root / name).write_text("value = 7\n", encoding="utf-8")
            report = root / "coverage.json"
            report.write_text(
                json.dumps(
                    {
                        "files": {
                            "first.py": {
                                "summary": {
                                    "covered_lines": 1,
                                    "num_statements": 2,
                                    "covered_branches": 1,
                                    "num_branches": 2,
                                }
                            },
                            "second.py": {
                                "summary": {
                                    "covered_lines": 8,
                                    "num_statements": 10,
                                    "covered_branches": 3,
                                    "num_branches": 6,
                                }
                            },
                        }
                    }
                ),
                encoding="utf-8",
            )
            output = io.StringIO()
            with redirect_stdout(output):
                main(
                    [str(root), "--coverage", "--coverage-report", str(report)]
                )
            assert_that(
                "coverage_total: lines=75.00% branches=50.00%"
                in output.getvalue(),
                equal_to(True),
            )

    def test_invalid_coverage_report_returns_error_code(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = 7\n", encoding="utf-8")
            report = Path(folder) / "coverage.json"
            report.write_text("{broken", encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                result = main(
                    [str(path), "--coverage", "--coverage-report", str(report)]
                )
            assert_that(result, equal_to(2))

    def test_type_errors_read_mypy_json_lines(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = 7\n", encoding="utf-8")
            report = Path(folder) / "mypy.jsonl"
            report.write_text(
                json.dumps(
                    {
                        "file": "sample.py",
                        "severity": "error",
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            output = io.StringIO()
            with redirect_stdout(output):
                main(
                    [str(path), "--type-errors", "--mypy-report", str(report)]
                )
            assert_that("type_errors = 1" in output.getvalue(), equal_to(True))

    def test_selected_class_design_metric_is_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text(
                "class Parcel:\n"
                " def read(self): return self.size\n"
                " def send(self): return self.route\n",
                encoding="utf-8",
            )
            output = io.StringIO()
            with redirect_stdout(output):
                main([str(path), "--lcom4"])
            assert_that(
                "lcom4 Parcel:1 = 2" in output.getvalue(), equal_to(True)
            )

    def test_implicit_any_is_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text(
                "def visible(value): return value\n", encoding="utf-8"
            )
            output = io.StringIO()
            with redirect_stdout(output):
                main([str(path), "--any-count"])
            assert_that(
                "any_count = 2 (неявных 2)" in output.getvalue(),
                equal_to(True),
            )

    def test_mutation_coverage_uses_ready_report(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = 7\n", encoding="utf-8")
            report = Path(folder) / "mutmut.json"
            report.write_text(
                json.dumps(
                    {
                        "killed": 17,
                        "survived": 3,
                        "no_tests": 2,
                        "total": 22,
                    }
                ),
                encoding="utf-8",
            )
            output = io.StringIO()
            with redirect_stdout(output):
                main(
                    [
                        str(path),
                        "--mutation-coverage",
                        "--mutation-report",
                        str(report),
                    ]
                )
            assert_that(
                "mutation_coverage = 77.27%" in output.getvalue(),
                equal_to(True),
            )

    def test_empty_mutation_report_has_no_data(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = 7\n", encoding="utf-8")
            report = Path(folder) / "mutmut.json"
            report.write_text(
                json.dumps(
                    {
                        "killed": 0,
                        "survived": 0,
                        "no_tests": 0,
                        "total": 0,
                    }
                ),
                encoding="utf-8",
            )
            output = io.StringIO()
            with redirect_stdout(output):
                main(
                    [
                        str(path),
                        "--mutation-coverage",
                        "--mutation-report",
                        str(report),
                    ]
                )
            assert_that(
                "mutation_coverage = нет данных "
                "(убито 0, выжило 0, без тестов 0)" in output.getvalue(),
                equal_to(True),
            )

    def test_dead_comments_uses_ruff(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("# value = 7\n", encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                main([str(path), "--dead-comments"])
            assert_that(
                "dead_comments = 1" in output.getvalue(), equal_to(True)
            )

    def test_style_reports_format_without_changing_source(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value=7\n", encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                main([str(path), "--style"])
            assert_that(
                "style: format=нет" in output.getvalue()
                and path.read_text(encoding="utf-8") == "value=7\n",
                equal_to(True),
            )

    def test_pylint_reports_diagnostic(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "sample.py"
            path.write_text("value = 7\n", encoding="utf-8")
            script = root / "pylint"
            script.write_text(
                "#!/usr/bin/env python3\nimport json, sys\n"
                f"print(json.dumps([{{'abspath': {str(path)!r}, "
                "'message-id': 'C0103', 'line': 1, 'column': 0, "
                "'message': 'Invalid name'}]))\n"
                "sys.exit(16)\n",
                encoding="utf-8",
            )
            script.chmod(0o755)
            output = io.StringIO()
            with (
                patch("pyrobocop.strict_analysis.binary", return_value=(str(script),)),
                redirect_stdout(output),
            ):
                main([str(path), "--pylint"])
            assert_that(
                "pylint = 1" in output.getvalue()
                and "C0103" in output.getvalue(),
                equal_to(True),
            )

    def test_exact_clones_cover_each_copy(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = (
                "def task(value):\n"
                "    result = value + 1\n"
                "    if result > 2:\n"
                "        result += 3\n"
                "    return result\n"
            )
            (root / "one.py").write_text(source, encoding="utf-8")
            (root / "two.py").write_text(source, encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                main([str(root), "--exact-clones"])
            assert_that(
                output.getvalue().count("exact_clones = 100.00%"), equal_to(2)
            )

    def test_empty_source_reports_missing_clone_data(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "empty.py"
            path.write_text("", encoding="utf-8")
            (Path(folder) / "sample.py").write_text(
                "value = 7\n", encoding="utf-8"
            )
            output = io.StringIO()
            with redirect_stdout(output):
                main([folder])
            assert_that(
                all(
                    f"{key} = нет данных" in output.getvalue()
                    for key in (
                        "exact_clones",
                        "parametrized_clones",
                        "gapped_clones",
                        "structural_clones",
                    )
                )
                and "Итог: файлов 2," in output.getvalue()
                and "ошибок 0" in output.getvalue(),
                equal_to(True),
            )

    def test_exact_clones_accept_relative_project_path(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = (
                "def task(value):\n"
                "    result = value + 1\n"
                "    if result > 2:\n"
                "        result += 3\n"
                "    return result\n"
            )
            (root / "one.py").write_text(source, encoding="utf-8")
            (root / "two.py").write_text(source, encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                main([os.path.relpath(root), "--exact-clones"])
            assert_that(
                output.getvalue().count("exact_clones = 100.00%"), equal_to(2)
            )

    def test_exact_clones_ignore_comments(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first = (
                "def task(value):\n"
                "    # first note\n"
                "    result = value + 1\n"
                "    if result > 2:\n"
                "        result += 3\n"
                "    return result\n"
            )
            (root / "one.py").write_text(first, encoding="utf-8")
            (root / "two.py").write_text(
                first.replace("first note", "second note"),
                encoding="utf-8",
            )
            output = io.StringIO()
            with redirect_stdout(output):
                main([str(root), "--exact-clones"])
            assert_that(
                "exact_clones = 100.00%" in output.getvalue(),
                equal_to(True),
            )

    def test_warning_does_not_fail_run(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = None\n", encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                result = main([str(path), "--none-count"])
            assert_that(result, equal_to(0))

    def test_only_selected_metric_is_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = None\n", encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                main([str(path), "--none-count"])
            assert_that("cyclomatic" in output.getvalue(), equal_to(False))

    def test_verbose_report_has_source_link(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = None\n", encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                main([str(path), "--none-count", "-v"])
            assert_that("https://" in output.getvalue(), equal_to(True))

    def test_syntax_error_fails_run(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("def broken(:\n", encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                result = main([str(path), "--cyclomatic"])
            assert_that(result, equal_to(2))
            self.assertIn("SyntaxError", output.getvalue())

    def test_project_config_sets_none_threshold(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = None\n", encoding="utf-8")
            (Path(folder) / "pyrobocop.toml").write_text(
                "[thresholds]\nmax_none_count = 1\n", encoding="utf-8"
            )
            output = io.StringIO()
            with redirect_stdout(output):
                main([str(path), "--none-count"])
            assert_that("ПРЕДУПРЕЖДЕНИЕ" in output.getvalue(), equal_to(False))

    def test_cli_threshold_overrides_project_config(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = None\n", encoding="utf-8")
            (Path(folder) / "pyrobocop.toml").write_text(
                "[thresholds]\nmax_none_count = 1\n", encoding="utf-8"
            )
            output = io.StringIO()
            with redirect_stdout(output):
                main([str(path), "--none-count", "--max-none-count", "0"])
            assert_that("ПРЕДУПРЕЖДЕНИЕ" in output.getvalue(), equal_to(True))

    def test_unknown_config_key_fails_run(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = 1\n", encoding="utf-8")
            (Path(folder) / "pyrobocop.toml").write_text(
                "[thresholds]\nmax_typo = 1\n", encoding="utf-8"
            )
            with redirect_stdout(io.StringIO()):
                result = main([str(path), "--none-count"])
            assert_that(result, equal_to(2))

    def test_invalid_config_threshold_fails_run(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = 1\n", encoding="utf-8")
            (Path(folder) / "pyrobocop.toml").write_text(
                "[thresholds]\nmax_none_count = -1\n", encoding="utf-8"
            )
            with redirect_stdout(io.StringIO()):
                result = main([str(path), "--none-count"])
            assert_that(result, equal_to(2))

    def test_default_report_includes_dead_code(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("def unused():\n    pass\n", encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                main([str(path)])
            assert_that("dead_code = 1" in output.getvalue(), equal_to(True))

    def test_default_report_runs_new_checks_without_external_reports(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("# value = 7\n", encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                main([str(path)])
            assert_that(
                all(
                    item in output.getvalue()
                    for item in (
                        "coverage = нет данных",
                        "type_errors = нет данных",
                        "exact_clones = 0.00%",
                        "dead_comments = 1",
                        "mutation_coverage = нет данных",
                    )
                ),
                equal_to(True),
            )

    def test_none_report_points_to_source(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = None\n", encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                main([str(path), "--none-count"])
            assert_that(
                "sample.py:1:" in output.getvalue()
                and "->" in output.getvalue(),
                equal_to(True),
            )

    def test_dead_code_uses_references_from_other_files(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "source.py").write_text(
                "def shared():\n    return 17\n", encoding="utf-8"
            )
            (Path(folder) / "usage.py").write_text(
                "from source import shared\nshared()\n", encoding="utf-8"
            )
            output = io.StringIO()
            with redirect_stdout(output):
                main([folder, "--dead-code"])
            assert_that(output.getvalue().count("dead_code = 0"), equal_to(2))

    def test_selected_none_metric_excludes_dead_code(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = None\n", encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                main([str(path), "--none-count"])
            assert_that("dead_code" in output.getvalue(), equal_to(False))

    def test_malformed_config_fails_run(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = 1\n", encoding="utf-8")
            (Path(folder) / "pyrobocop.toml").write_text(
                "[thresholds\n", encoding="utf-8"
            )
            with redirect_stdout(io.StringIO()):
                result = main([str(path), "--none-count"])
            assert_that(result, equal_to(2))

    def test_valid_file_is_reported_after_syntax_error(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "broken.py").write_text(
                "def broken(:\n", encoding="utf-8"
            )
            (Path(folder) / "valid.py").write_text(
                "def unused():\n    pass\n", encoding="utf-8"
            )
            output = io.StringIO()
            with redirect_stdout(output):
                main([folder, "--dead-code"])
            assert_that(
                "valid.py\n  dead_code = 1" in output.getvalue(),
                equal_to(True),
            )


if __name__ == "__main__":
    unittest.main()
