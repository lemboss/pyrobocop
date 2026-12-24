"""Проверка списка зависимостей для установки из исходников."""

import unittest
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib


class TestDependencies(unittest.TestCase):
    """Список для pip содержит те же прямые зависимости, что и пакет."""

    def test_requirements_match_package_dependencies(self):
        root = Path(__file__).resolve().parents[1]
        with (root / "pyproject.toml").open("rb") as stream:
            dependencies = tomllib.load(stream)["project"]["dependencies"]
        entries = (root / "requirements.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(dependencies + ["-e ."], entries)
