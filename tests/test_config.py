"""Проверки загрузки порогов анализируемого проекта."""

import os
import tempfile
import unittest
from pathlib import Path

from pyrobocop import config

try:
    from hamcrest import assert_that, equal_to
except ImportError:
    from tests.matchers import assert_that, equal_to


class TestConfig(unittest.TestCase):
    """Проверяет границы файла порогов и исходные значения."""

    def test_directory_config_is_loaded(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "pyrobocop.toml").write_text("[thresholds]\nmax_cyclomatic = 19\n", encoding="utf-8")
            assert_that(config.load(Path(folder))["max_cyclomatic"], equal_to(19))

    def test_missing_config_uses_current_thresholds(self):
        with tempfile.TemporaryDirectory() as folder:
            assert_that(config.load(Path(folder))["max_function_lines"], equal_to(20))

    def test_coverage_threshold_defaults_to_one_hundred_percent(self):
        with tempfile.TemporaryDirectory() as folder:
            assert_that(config.load(Path(folder))["min_coverage"], equal_to(100))

    def test_boolean_threshold_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "pyrobocop.toml").write_text("[thresholds]\nmax_none_count = true\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                config.load(Path(folder))

    def test_nan_threshold_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "pyrobocop.toml").write_text("[thresholds]\nmin_maintainability = nan\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                config.load(Path(folder))

    @unittest.skipIf(os.name == "nt", "Права каталога в Windows проверяются иначе")
    def test_unreadable_config_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "project"
            path.mkdir()
            (path / "pyrobocop.toml").write_text("[thresholds]\nmax_none_count = 3\n", encoding="utf-8")
            os.chmod(path, 0)
            try:
                try:
                    config.load(path)
                    rejected = False
                except ValueError:
                    rejected = True
            finally:
                os.chmod(path, 0o700)
            assert_that(rejected, equal_to(True))
