"""Проверки показателей явных и неявных типов."""

import ast
import unittest

from pyrobocop import type_metrics

try:
    from hamcrest import assert_that, equal_to
except ImportError:
    from tests.matchers import assert_that, equal_to


class TestTypeMetrics(unittest.TestCase):
    """Проверяет аннотации публичных функций и появление Any."""

    def test_missing_annotations_count_as_implicit_any(self):
        tree = ast.parse(
            "from typing import Any\n"
            "def visible(left: int, right) -> Any: pass\n"
            "def _hidden(value): pass\n"
        )
        assert_that(
            type_metrics.annotations(tree),
            equal_to(
                {
                    "functions": 0.0,
                    "parameters": 50.0,
                    "any": 2,
                    "implicit_any": 1,
                }
            ),
        )

    def test_receiver_is_excluded_from_parameter_ratio(self):
        tree = ast.parse(
            "class Parcel:\n def show(self, value: int) -> str: pass\n"
        )
        assert_that(
            type_metrics.annotations(tree)["parameters"], equal_to(100.0)
        )

    def test_nested_explicit_any_is_counted(self):
        tree = ast.parse("value: list[typing.Any]\n")
        assert_that(type_metrics.annotations(tree)["any"], equal_to(1))

    def test_missing_return_is_an_implicit_any(self):
        tree = ast.parse("def visible(): pass\n")
        assert_that(
            type_metrics.annotations(tree)["implicit_any"], equal_to(1)
        )
