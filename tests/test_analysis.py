"""Проверки поиска исходных файлов и объектов."""

import tempfile
import unittest
from pathlib import Path

from pyrobocop import analysis

try:
    from hamcrest import assert_that, equal_to
except ImportError:
    from tests.matchers import assert_that, equal_to


class TestAnalysis(unittest.TestCase):
    """Проверяет рекурсивный обход и синтаксическую модель."""

    def test_directory_is_scanned_recursively(self):
        with tempfile.TemporaryDirectory() as folder:
            nested = Path(folder) / "nested"
            nested.mkdir()
            (nested / "module.py").write_text("value = 1\n", encoding="utf-8")
            paths = analysis.paths(Path(folder))
            assert_that([path.name for path in paths], equal_to(["module.py"]))

    def test_symbols_include_global_class_and_function(self):
        source = "value = 1\nclass Box: pass\ndef task(x: int) -> str: pass\n"
        assert_that([entry["name"] for entry in analysis.symbols(source)], equal_to(["value", "Box", "task"]))

    def test_imports_keep_source_order(self):
        source = "import os\nfrom pathlib import Path\n"
        assert_that([entry["module"] for entry in analysis.imports(source)], equal_to(["os", "pathlib"]))


if __name__ == "__main__":
    unittest.main()
