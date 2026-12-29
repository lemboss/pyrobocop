"""Проверки результатов внешних статических анализаторов."""

import sys
import tempfile
import unittest
from pathlib import Path

from pyrobocop import external_tools

try:
    from hamcrest import assert_that, equal_to
except ImportError:
    from tests.matchers import assert_that, equal_to


class TestExternalTools(unittest.TestCase):
    """Проверяет доли клонов и находки внешних команд."""

    def test_empty_source_has_no_clone_data(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "empty.py"
            assert_that(
                external_tools.shares({"duplicates": []}, {path: ""})[path][
                    "exact"
                ],
                equal_to("нет данных"),
            )

    def test_exact_clone_covers_both_copies(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first = root / "first.py"
            second = root / "second.py"
            sources = {first: "a\nb\nc\n", second: "a\nb\nc\n"}
            data = {
                "duplicates": [
                    {
                        "kind": "exact",
                        "firstFile": {
                            "name": str(first),
                            "start": 1,
                            "end": 3,
                        },
                        "secondFile": {
                            "name": str(second),
                            "start": 1,
                            "end": 3,
                        },
                    }
                ]
            }
            assert_that(
                external_tools.shares(data, sources)[first]["exact"],
                equal_to(100.0),
            )

    def test_comment_finder_accepts_diagnostic_exit_code(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "sample.py"
            script = root / "ruff.py"
            script.write_text(
                "import json, sys\n"
                f"print(json.dumps([{{'filename': {str(path)!r}, "
                "'code': 'ERA001'}]))\n"
                "sys.exit(1)\n",
                encoding="utf-8",
            )
            assert_that(
                external_tools.comments([path], (sys.executable, str(script)))[
                    path
                ],
                equal_to(1),
            )

    def test_missing_ruff_command_is_an_error(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            with self.assertRaisesRegex(ValueError, "Ruff недоступен"):
                external_tools.comments([path], (str(path.parent / "absent"),))

    def test_style_finds_unformatted_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value=7\n", encoding="utf-8")
            assert_that(
                external_tools.style([path])[path]["formatted"],
                equal_to(False),
            )

    def test_style_accepts_formatted_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = 7\n", encoding="utf-8")
            assert_that(
                external_tools.style([path])[path],
                equal_to({"formatted": True, "violations": []}),
            )

    def test_style_finds_pep8_violation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = 7  \n", encoding="utf-8")
            assert_that(
                [
                    item["code"]
                    for item in external_tools.style([path])[path][
                        "violations"
                    ]
                ],
                equal_to(["W291"]),
            )

    def test_pylint_accepts_diagnostic_exit_code(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "sample.py"
            script = root / "pylint.py"
            script.write_text(
                "import json, sys\n"
                f"print(json.dumps([{{'abspath': {str(path)!r}, "
                "'message-id': 'C0103', 'line': 1, 'column': 0, "
                "'message': 'Invalid name'}]))\n"
                "sys.exit(16)\n",
                encoding="utf-8",
            )
            assert_that(
                external_tools.pylint([path], (sys.executable, str(script)))[
                    path
                ][0]["message-id"],
                equal_to("C0103"),
            )

    def test_pylint_rejects_usage_error(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "sample.py"
            script = root / "pylint.py"
            script.write_text("import sys\nsys.exit(32)\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Pylint не проверил"):
                external_tools.pylint([path], (sys.executable, str(script)))

    def test_pylint_rejects_malformed_diagnostic(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "sample.py"
            script = root / "pylint.py"
            script.write_text(
                "import json\n"
                f"print(json.dumps([{{'abspath': {str(path)!r}}}]))\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(
                ValueError, "Неверный формат отчёта Pylint"
            ):
                external_tools.pylint([path], (sys.executable, str(script)))

    def test_missing_jscpd_command_is_an_error(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            with self.assertRaisesRegex(ValueError, "jscpd недоступен"):
                external_tools.clones(
                    {path: "value = 7\n"}, (str(path.parent / "absent"),)
                )
