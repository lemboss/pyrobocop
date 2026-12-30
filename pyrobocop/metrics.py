"""Расчёт метрик по исходному коду Python и его синтаксическому дереву."""

import ast
import re

from ccloc.counter import count_lines
from cognitive_complexity.api import get_cognitive_complexity
from complexipy import code_complexity
from flake8.main.application import Application
from lizard import analyze_file
from radon.metrics import h_visit_ast, mi_visit
from radon.raw import analyze
from radon.visitors import ComplexityVisitor

from pyrobocop import analysis


FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def project_lines(path, paths):
    result = count_lines(path, {".py"}, analysis.EXCLUDED).get(".py", {})
    if result.get("files") != len(paths):
        raise ValueError(f"ccloc подсчитал не все файлы Python в {path}")
    return result


def functions(tree):
    return [node for node in ast.walk(tree) if isinstance(node, FUNCTIONS)]


def classes(tree):
    return [node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]


def lengths(source):
    """Radon уточняет длину, если Lizard не нашёл точные границы."""
    report = analyze_file.analyze_source_code("source.py", source)
    entries = {
        (item.start_line, item.end_line): item.nloc
        for item in report.function_list
    }
    values = {}
    for node in functions(ast.parse(source)):
        bounds = (node.lineno, node.end_lineno)
        if bounds in entries:
            values[node.lineno] = entries[bounds]
        else:
            values[node.lineno] = analyze(
                ast.get_source_segment(source, node)
            ).sloc
    return values


def function_lines(source, node):
    return lengths(source)[node.lineno]


def class_methods(node):
    return len(ComplexityVisitor.from_ast(node).classes[0].methods)


def cyclomatic(node):
    return ComplexityVisitor.from_ast(node).functions[0].complexity


def complexities(source):
    """Complexipy оценивает вложенные функции отдельно при пропуске в общем отчёте."""
    report = code_complexity(source, no_ignore=True, with_plans=False)
    entries = {item.line_start: item.complexity for item in report.functions}
    values = {}
    for node in functions(ast.parse(source)):
        start = node.lineno
        if node.decorator_list:
            start = node.decorator_list[0].lineno
        if start in entries:
            values[node.lineno] = entries[start]
        else:
            segment = ast.get_source_segment(source, node)
            if segment is None:
                raise ValueError(f"Не удалось извлечь функцию {node.name}:{node.lineno}")
            isolated = code_complexity(segment, no_ignore=True, with_plans=False)
            values[node.lineno] = (
                isolated.functions[0].complexity
                if isolated.functions else get_cognitive_complexity(node)
            )
    return values


def cognitive(source, node):
    return complexities(source)[node.lineno]


def halstead(tree):
    report = h_visit_ast(tree).total
    return {
        "unique_operators": report.h1,
        "unique_operands": report.h2,
        "operators": report.N1,
        "operands": report.N2,
        "volume": round(report.volume, 2),
    }


def annotation_depth(path):
    application = Application()
    application.initialize([
        "--isolated",
        "--select=TAE002",
        "--max-annotations-complexity=0",
        "--disable-noqa",
        "--jobs=1",
        "--",
        str(path),
    ])
    if not any(
        item.plugin.entry_point.name == "TAE002"
        for item in application.plugins.checkers.tree
    ):
        raise ValueError("Flake8 не загрузил flake8-annotations-complexity")
    application.run_checks()
    if not application.file_checker_manager.results:
        raise ValueError(f"Flake8 не проверил файл {path}")
    _, diagnostics, _ = application.file_checker_manager.results[0]
    values = []
    for code, _, _, message, _ in diagnostics:
        if code in ("E902", "E999"):
            raise ValueError(f"Ошибка Flake8 при проверке {path} — {message}")
        if code == "TAE002":
            values.append(depth(message))
    return max(values, default=0)


def depth(message):
    match = re.fullmatch(r"too complex annotation \((\d+) > 0\)", message)
    if not match:
        raise ValueError(f"Неизвестный формат TAE002 {message}")
    return int(match.group(1))


def maintainability(source, tree):
    return round(mi_visit(source, multi=True), 2)
