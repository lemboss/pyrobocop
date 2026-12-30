"""Проверки чтения готовых отчётов внешних анализаторов."""

import json
import tempfile
import unittest
from pathlib import Path

from pyrobocop import reports

try:
    from hamcrest import assert_that, equal_to
except ImportError:
    from tests.matchers import assert_that, equal_to


class TestReports(unittest.TestCase):
    """Проверяет данные отчётов без запуска анализаторов."""

    def test_coverage_keeps_line_and_branch_denominators_separate(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "coverage.json"
            path.write_text(
                json.dumps(
                    {
                        "files": {
                            "sample.py": {
                                "summary": {
                                    "covered_lines": 7,
                                    "num_statements": 11,
                                    "covered_branches": 5,
                                    "num_branches": 8,
                                }
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            assert_that(
                reports.coverage(path, root / "sample.py", root),
                equal_to({"lines": 63.64, "branches": 62.5}),
            )

    def test_missing_coverage_has_no_data(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            assert_that(
                reports.coverage(
                    root / "absent.json", root / "sample.py", root
                ),
                equal_to("нет данных"),
            )

    def test_coverage_matches_report_root_when_scanning_subdirectory(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            report = root / "coverage.json"
            report.write_text(
                json.dumps(
                    {
                        "files": {
                            "src/sample.py": {
                                "summary": {
                                    "covered_lines": 3,
                                    "num_statements": 4,
                                }
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            assert_that(
                reports.coverage(report, root / "src/sample.py", root / "src"),
                equal_to({"lines": 75.0, "branches": "нет данных"}),
            )

    def test_coverage_total_weights_files_by_statement_and_branch_counts(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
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
                            "excluded.py": {
                                "summary": {
                                    "covered_lines": 0,
                                    "num_statements": 100,
                                    "covered_branches": 0,
                                    "num_branches": 100,
                                }
                            },
                        }
                    }
                ),
                encoding="utf-8",
            )
            assert_that(
                reports.coverage_total(
                    report, [root / "first.py", root / "second.py"], root
                ),
                equal_to({
                    "lines": 75.0, "branches": 50.0,
                    "covered_lines": 9, "num_statements": 12,
                }),
            )

    def test_coverage_total_has_no_data_when_a_file_is_missing(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            report = root / "coverage.json"
            report.write_text(
                json.dumps(
                    {
                        "files": {
                            "first.py": {
                                "summary": {"covered_lines": 1, "num_statements": 2}
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            assert_that(
                reports.coverage_total(
                    report, [root / "first.py", root / "second.py"], root
                ),
                equal_to("нет данных"),
            )

    def test_coverage_total_has_no_branch_data_without_branch_measurement(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            report = root / "coverage.json"
            report.write_text(
                json.dumps(
                    {
                        "files": {
                            "first.py": {
                                "summary": {"covered_lines": 1, "num_statements": 2}
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            assert_that(
                reports.coverage_total(report, [root / "first.py"], root),
                equal_to({
                    "lines": 50.0, "branches": "нет данных",
                    "covered_lines": 1, "num_statements": 2,
                }),
            )

    def test_coverage_total_rejects_malformed_file_entries(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            report = root / "coverage.json"
            report.write_text('{"files": []}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Неверный формат отчёта покрытия"):
                reports.coverage_total(report, [root / "first.py"], root)

    def test_mypy_counts_only_errors_for_selected_file(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "mypy.jsonl"
            path.write_text(
                "\n".join(
                    json.dumps(item)
                    for item in [
                        {"file": "sample.py", "severity": "error"},
                        {"file": "sample.py", "severity": "note"},
                        {"file": "other.py", "severity": "error"},
                        {"file": "sample.py", "severity": "error"},
                    ]
                ),
                encoding="utf-8",
            )
            assert_that(
                reports.types(path, root / "sample.py", root), equal_to(2)
            )

    def test_mypy_matches_report_root_when_scanning_subdirectory(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            report = root / "mypy.jsonl"
            report.write_text(
                json.dumps({"file": "src/sample.py", "severity": "error"}),
                encoding="utf-8",
            )
            assert_that(
                reports.types(report, root / "src/sample.py", root / "src"),
                equal_to(1),
            )

    def test_mutation_counts_keep_untested_cases_visible(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "mutmut.json"
            path.write_text(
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
            assert_that(
                reports.mutations(path),
                equal_to(
                    {
                        "killed": 17,
                        "survived": 3,
                        "no_tests": 2,
                        "total": 22,
                        "coverage": 77.27,
                    }
                ),
            )

    def test_mutation_coverage_includes_cases_without_tests(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "mutmut.json"
            path.write_text(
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
            assert_that(reports.mutations(path)["coverage"], equal_to(77.27))
