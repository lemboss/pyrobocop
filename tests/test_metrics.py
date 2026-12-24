"""Проверки расчёта метрик на небольших фрагментах Python."""

import ast
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from pyrobocop import metrics

try:
    from hamcrest import assert_that, equal_to
except ImportError:
    from tests.matchers import assert_that, equal_to


class TestMetrics(unittest.TestCase):
    """Проверяет независимые правила подсчёта метрик."""

    def test_function_lines_exclude_blank_and_comment_lines(self):
        source = "def task():\n    value = 1\n\n    # note\n    return value\n"
        node = ast.parse(source).body[0]
        assert_that(metrics.function_lines(source, node), equal_to(3))

    def test_function_lines_exclude_decorators(self):
        source = "@cached\ndef task():\n    return 17\n"
        assert_that(
            metrics.function_lines(source, ast.parse(source).body[0]),
            equal_to(2)
        )

    def test_class_methods_count_direct_methods_only(self):
        source = (
            "class Box:\n def one(self):\n  def nested(): pass\n"
            " def two(self): pass\n"
        )
        node = ast.parse(source).body[0]
        assert_that(metrics.class_methods(node), equal_to(2))

    def test_class_methods_include_conditional_definitions(self):
        source = "class Box:\n if enabled:\n  def read(self): pass\n"
        node = ast.parse(source).body[0]
        assert_that(metrics.class_methods(node), equal_to(1))

    def test_cyclomatic_counts_decisions_in_a_function(self):
        source = "def task(x):\n if x and x > 2:\n  return x\n return 0\n"
        node = ast.parse(source).body[0]
        assert_that(metrics.cyclomatic(node), equal_to(3))

    def test_cyclomatic_excludes_nested_function_decisions(self):
        source = "def outer():\n def inner(x):\n  if x: return x\n return 1\n"
        node = ast.parse(source).body[0]
        assert_that(metrics.cyclomatic(node), equal_to(1))

    def test_cyclomatic_excludes_the_default_case(self):
        source = (
            "async def task(x):\n match x:\n"
            "  case 17: return 7\n  case _: return 0\n"
        )
        node = ast.parse(source).body[0]
        assert_that(metrics.cyclomatic(node), equal_to(2))

    def test_cognitive_penalizes_nesting(self):
        source = "def task(x, y):\n if x:\n  if y:\n   return 1\n return 0\n"
        assert_that(
            metrics.cognitive(source, ast.parse(source).body[0]),
            equal_to(3)
        )

    def test_cognitive_counts_else(self):
        source = "def task(x):\n if x: return 7\n else: return 19\n"
        assert_that(
            metrics.cognitive(source, ast.parse(source).body[0]),
            equal_to(2)
        )

    def test_halstead_counts_volume_for_one_binary_operation(self):
        node = ast.parse("value = left + right")
        assert_that(metrics.halstead(node)["volume"], equal_to(4.75))

    def test_maintainability_is_bounded_for_empty_file(self):
        assert_that(
            metrics.maintainability("", ast.parse("")),
            equal_to(100.0)
        )

    def test_maintainability_ignores_files_without_operators(self):
        source = "def task():\n    return 23\n"
        assert_that(
            metrics.maintainability(source, ast.parse(source)),
            equal_to(100.0)
        )

    def test_maintainability_uses_the_radon_index(self):
        source = "def task(x):\n    return x + 17\n"
        assert_that(
            metrics.maintainability(source, ast.parse(source)),
            equal_to(88.56)
        )

    def test_annotation_depth_counts_nested_generics(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "task.py"
            source = "value: dict[str, dict[str, dict[str, int]]]"
            path.write_text(source, encoding="utf-8")
            assert_that(metrics.annotation_depth(path), equal_to(4))

    def test_annotation_depth_is_zero_without_annotations(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "task.py"
            path.write_text("value = 19\n", encoding="utf-8")
            assert_that(metrics.annotation_depth(path), equal_to(0))

    def test_annotation_depth_uses_the_largest_diagnostic(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "task.py"
            source = "first: int\nsecond: 'list[dict[str, int]]'  # noqa\n"
            path.write_text(source, encoding="utf-8")
            assert_that(metrics.annotation_depth(path), equal_to(3))

    def test_annotation_depth_rejects_unreadable_files(self):
        with TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                metrics.annotation_depth(Path(directory) / "missing.py")

    def test_complexities_match_decorated_functions_by_definition_line(self):
        source = "@cached\ndef task(x):\n if x: return 7\n"
        assert_that(metrics.complexities(source), equal_to({2: 1}))

    def test_complexities_include_nested_decisions_in_the_outer_function(self):
        source = "def outer():\n def inner(x):\n  if x: return 19\n return 3\n"
        assert_that(metrics.complexities(source), equal_to({1: 2, 2: 1}))

    def test_nested_match_keeps_its_complexity(self):
        source = (
            "def outer():\n"
            " def inner(x):\n"
            "  match x:\n"
            "   case 1: return 3\n"
            "   case _: return 4\n"
            " return inner(2)\n"
        )
        assert_that(metrics.complexities(source)[2], equal_to(1))

    def test_nested_async_for_keeps_its_complexity(self):
        source = (
            "def outer():\n"
            " async def inner(xs):\n"
            "  async for x in xs:\n"
            "   if x: return 3\n"
            " return 2\n"
        )
        assert_that(metrics.complexities(source)[2], equal_to(3))

    def test_lengths_distinguish_functions_with_the_same_name(self):
        source = "def task():\n pass\ndef task():\n value = 5\n return value\n"
        assert_that(metrics.lengths(source), equal_to({1: 2, 3: 3}))

    def test_lengths_count_nested_functions_separately(self):
        source = "def outer():\n def inner(x):\n  if x: return 19\n return 3\n"
        assert_that(metrics.lengths(source), equal_to({1: 3, 2: 2}))

    def test_lengths_include_single_line_functions(self):
        source = "def task(): pass\n"
        assert_that(metrics.lengths(source), equal_to({1: 1}))

    def test_lengths_include_outer_functions_with_single_line_closures(self):
        source = "def outer():\n def inner(): pass\n return 3\n"
        assert_that(metrics.lengths(source), equal_to({1: 3, 2: 1}))


if __name__ == "__main__":
    unittest.main()
