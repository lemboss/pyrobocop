"""Проверки текстового интерфейса командной строки."""

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from pyrobocop.cli import main

try:
    from hamcrest import assert_that, equal_to
except ImportError:
    from tests.matchers import assert_that, equal_to


class TestCli(unittest.TestCase):
    """Проверяет выбор метрик и результат запуска."""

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
            with redirect_stdout(io.StringIO()):
                result = main([str(path), "--all"])
            assert_that(result, equal_to(2))

    def test_project_config_sets_none_threshold(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = None\n", encoding="utf-8")
            (Path(folder) / "pyrobocop.toml").write_text("[thresholds]\nmax_none_count = 1\n", encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                main([str(path), "--none-count"])
            assert_that("ПРЕДУПРЕЖДЕНИЕ" in output.getvalue(), equal_to(False))

    def test_cli_threshold_overrides_project_config(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = None\n", encoding="utf-8")
            (Path(folder) / "pyrobocop.toml").write_text("[thresholds]\nmax_none_count = 1\n", encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                main([str(path), "--none-count", "--max-none-count", "0"])
            assert_that("ПРЕДУПРЕЖДЕНИЕ" in output.getvalue(), equal_to(True))

    def test_unknown_config_key_fails_run(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = 1\n", encoding="utf-8")
            (Path(folder) / "pyrobocop.toml").write_text("[thresholds]\nmax_typo = 1\n", encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                result = main([str(path), "--none-count"])
            assert_that(result, equal_to(2))

    def test_invalid_config_threshold_fails_run(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = 1\n", encoding="utf-8")
            (Path(folder) / "pyrobocop.toml").write_text("[thresholds]\nmax_none_count = -1\n", encoding="utf-8")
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

    def test_none_report_points_to_source(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = None\n", encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                main([str(path), "--none-count"])
            assert_that("sample.py:1:" in output.getvalue() and "->" in output.getvalue(), equal_to(True))

    def test_dead_code_uses_references_from_other_files(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "source.py").write_text("def shared():\n    return 17\n", encoding="utf-8")
            (Path(folder) / "usage.py").write_text("from source import shared\nshared()\n", encoding="utf-8")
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
            (Path(folder) / "pyrobocop.toml").write_text("[thresholds\n", encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                result = main([str(path), "--none-count"])
            assert_that(result, equal_to(2))

    def test_valid_file_is_reported_after_syntax_error(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "broken.py").write_text("def broken(:\n", encoding="utf-8")
            (Path(folder) / "valid.py").write_text("def unused():\n    pass\n", encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                main([folder, "--dead-code"])
            assert_that("valid.py\n  dead_code = 1" in output.getvalue(), equal_to(True))


if __name__ == "__main__":
    unittest.main()
