"""Проверки поиска явного и возможного None."""

import ast
import unittest
from pathlib import Path

from pyrobocop import none_analysis

try:
    from hamcrest import assert_that, equal_to
except ImportError:
    from tests.matchers import equal_to

    def assert_that(actual, matcher, reason):
        matched, message = matcher(actual)
        if not matched:
            raise AssertionError(f"{reason}\n{message}")


def findings(source):
    return none_analysis.find(source, ast.parse(source), Path("src/pkg/cache.py"), Path("src"))


class TestNoneAnalysis(unittest.TestCase):
    """Проверяет координаты, контекст и причины появления None."""

    def test_analyzer_has_separate_module(self):
        from pyrobocop.none_analysis.analyzer import find

        source = "value = None"
        assert_that(
            [item["category"] for item in find(
                source, ast.parse(source), Path("src/pkg/cache.py"), Path("src")
            )],
            equal_to(["explicit"]),
            "Отдельный модуль не находит явный None",
        )

    def test_literal_has_character_position(self):
        source = "цвет = None"
        assert_that(
            [(item["path"], item["line"], item["column"], item["module"], item["source"]) for item in findings(source)],
            equal_to([("pkg/cache.py", 1, 8, "pkg.cache", source)]),
            "Координаты литерала не совпадают с исходным текстом",
        )

    def test_comments_and_strings_are_ignored(self):
        assert_that(findings("value = 'None' # None"), equal_to([]), "Текст принят за литерал None")

    def test_nested_returns_belong_to_their_functions(self):
        source = "class Box:\n def load(self):\n  def read(): return\n  return None"
        assert_that(
            [(item["object"], item["category"]) for item in findings(source)],
            equal_to([("pkg.cache.Box.load.read", "bare_return"), ("pkg.cache.Box.load", "explicit")]),
            "Возвраты отнесены к неверным функциям",
        )

    def test_async_function_can_finish_without_return(self):
        source = "async def read(key):\n if key: return 19"
        assert_that(
            [item["category"] for item in findings(source)],
            equal_to(["fallthrough"]),
            "Пропущен путь до конца асинхронной функции",
        )

    def test_function_with_two_exits_cannot_fall_through(self):
        source = "def read(key):\n if key: return 13\n else: raise LookupError"
        assert_that(findings(source), equal_to([]), "Найден невозможный выход без возврата")

    def test_inner_return_doesnt_close_outer_function(self):
        source = "def load():\n def read(): return 37"
        assert_that(
            [item["object"] for item in findings(source)],
            equal_to(["pkg.cache.load"]),
            "Возврат вложенной функции скрыл выход из внешней",
        )

    def test_get_requires_one_argument_without_default(self):
        source = "store.get(key)\nstore.get(key, 13)\nstore.get(key, default=9)\nstore.get()"
        assert_that(
            [(item["line"], item["category"]) for item in findings(source)],
            equal_to([(1, "get")]),
            "Неверно определён вызов get без значения по умолчанию",
        )

    def test_infinite_loop_cannot_fall_through(self):
        assert_that(findings("def run():\n while True: pass"), equal_to([]), "Бесконечный цикл признан конечным")

    def test_final_return_closes_all_paths(self):
        source = "def read():\n try: work()\n finally: return 23"
        assert_that(findings(source), equal_to([]), "Пропущен безусловный возврат из finally")

    def test_generator_doesnt_return_none_on_exhaustion(self):
        assert_that(findings("def stream(): yield 17"), equal_to([]), "Генератор принят за обычную функцию")

    def test_break_can_skip_loop_else(self):
        source = "def search(items):\n for item in items: break\n else: return 19"
        assert_that(
            [item["category"] for item in findings(source)],
            equal_to(["fallthrough"]),
            "Пропущен выход из цикла в обход else",
        )

    def test_match_with_fallback_cannot_fall_through(self):
        source = "def read(key):\n match key:\n  case 5: return 7\n  case _: return 11"
        assert_that(findings(source), equal_to([]), "Пропущен обязательный возврат из match")

    def test_suppressed_exception_can_reach_end(self):
        source = "def read(context):\n with context: raise LookupError"
        assert_that(
            [item["category"] for item in findings(source)],
            equal_to(["fallthrough"]),
            "Пропущен выход после подавленного исключения",
        )
