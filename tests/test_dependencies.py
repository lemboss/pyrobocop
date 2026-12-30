"""Проверка списка зависимостей для установки из исходников."""

import re
import unittest
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

try:
    from hamcrest import assert_that, equal_to
except ImportError:
    from tests.matchers import assert_that, equal_to


class TestDependencies(unittest.TestCase):
    """Список для pip содержит те же прямые зависимости, что и пакет."""

    def test_selected_tools_are_available_for_installation(self):
        root = Path(__file__).resolve().parents[1]
        with (root / "pyproject.toml").open("rb") as stream:
            tools = tomllib.load(stream)["project"][
                "optional-dependencies"
            ].get("tools", [])
        assert_that(
            {re.split(r"[<=>!~]", item, maxsplit=1)[0] for item in tools},
            equal_to({"coverage", "mutmut", "mypy", "ccloc", "pylint"}),
        )

    def test_strict_analyzers_are_available_for_installation(self):
        root = Path(__file__).resolve().parents[1]
        with (root / "pyproject.toml").open("rb") as stream:
            analyzers = tomllib.load(stream)["project"]["optional-dependencies"]["analyzers"]
        assert_that(
            {re.split(r"[<=>!~]", item, maxsplit=1)[0] for item in analyzers},
            equal_to({"wemake-python-styleguide", "pyright", "basedpyright",
                      "import-linter", "tach", "semgrep", "bandit"}),
        )

    def test_default_checks_have_runtime_commands(self):
        root = Path(__file__).resolve().parents[1]
        with (root / "pyproject.toml").open("rb") as stream:
            dependencies = tomllib.load(stream)["project"]["dependencies"]
        assert_that(
            {item.split("==")[0] for item in dependencies}
            >= {"jscpd", "ruff"},
            equal_to(True),
        )

    def test_requirements_match_package_dependencies(self):
        root = Path(__file__).resolve().parents[1]
        with (root / "pyproject.toml").open("rb") as stream:
            dependencies = tomllib.load(stream)["project"]["dependencies"]
        entries = (
            (root / "requirements.txt")
            .read_text(encoding="utf-8")
            .splitlines()
        )
        assert_that(entries, equal_to(dependencies + ["."]))

    def test_extended_installation_includes_all_optional_tools(self):
        root = Path(__file__).resolve().parents[1]
        with (root / "pyproject.toml").open("rb") as stream:
            extras = tomllib.load(stream)["project"]["optional-dependencies"]
        assert_that(extras["extended"], equal_to(["pyrobocop[tools,analyzers]"]))
        entries = (root / "requirements-extended.txt").read_text(encoding="utf-8").splitlines()
        assert_that(entries, equal_to([".[extended]"]))
