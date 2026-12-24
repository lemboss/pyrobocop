"""Текстовый интерфейс статического анализатора."""

import argparse
import ast
import tokenize
from pathlib import Path

import vulture

from pyrobocop import analysis, config, metrics, none_analysis


METRICS = {
    "function_lines": (
        "Строки функции", "NLOC функции по Lizard или SLOC по Radon при пропуске",
        "https://github.com/terryyin/lizard https://radon.readthedocs.io/en/master/api.html",
    ),
    "class_methods": (
        "Методы класса", "Число методов класса по Radon",
        "https://radon.readthedocs.io/en/master/api.html",
    ),
    "cyclomatic": (
        "Цикломатическая сложность", "Сложность функции по Radon",
        "https://radon.readthedocs.io/en/master/api.html",
    ),
    "cognitive": (
        "Когнитивная сложность", "Оценка по complexipy или cognitive-complexity при повторном пропуске",
        "https://complexipy.com/api-reference/ https://github.com/Melevir/cognitive_complexity",
    ),
    "halstead": (
        "Объём Холстеда", "Операторы, операнды и объём по Radon",
        "https://radon.readthedocs.io/en/master/api.html",
    ),
    "maintainability": (
        "Индекс сопровождаемости", "Индекс по Radon с учётом многострочных строк",
        "https://radon.readthedocs.io/en/master/api.html",
    ),
    "none_count": (
        "Источники None", "Явные и возможные места появления None в исходном коде",
        "https://docs.python.org/3/library/ast.html",
    ),
    "annotation_depth": (
        "Глубина аннотаций", "Максимальная вложенность по правилу TAE002",
        "https://pypi.org/project/flake8-annotations-complexity/",
    ),
    "dead_code": (
        "Неиспользуемый код", "Кандидаты на неиспользуемый или недостижимый код по Vulture",
        "https://github.com/jendrikseipp/vulture",
    ),
    "imports": (
        "Импорты", "Синтаксические объявления import и from import, включая локальные",
        "https://docs.python.org/3/library/ast.html#ast.Import",
    ),
    "symbols": (
        "Глобальные имена", "Определения верхнего уровня, аннотации входов и выхода функций",
        "https://docs.python.org/3/library/ast.html#ast.FunctionDef",
    ),
}


def parser():
    command = argparse.ArgumentParser(prog="pyrobocop", description="Статические метрики качества проекта Python")
    command.add_argument("path", type=Path, help="Файл Python или директория для рекурсивного обхода")
    command.add_argument("--all", action="store_true", help="Показать все доступные метрики и перечни")
    command.add_argument("-v", "--verbose", action="store_true", help="Добавить определения метрик и ссылки")
    for key in METRICS:
        command.add_argument("--" + key.replace("_", "-"), action="store_true", help=METRICS[key][0])
    for key in config.DEFAULTS:
        command.add_argument(
            "--" + key.replace("_", "-"),
            type=float if key == "min_maintainability" else int,
            metavar="N",
        )
    return command


def selection(options):
    chosen = [key for key in METRICS if getattr(options, key)]
    return list(METRICS) if options.all else chosen or [
        key for key in METRICS if key not in ("imports", "symbols")
    ]


def warning(value, limit, lower=False):
    return value < limit if lower else value > limit


def name(path, root):
    return path.name if root.is_file() else str(path.relative_to(root))


def functions(source, tree, key, limit):
    nodes = metrics.functions(tree)
    values = {
        "function_lines": lambda: metrics.lengths(source),
        "cyclomatic": lambda: {node.lineno: metrics.cyclomatic(node) for node in nodes},
        "cognitive": lambda: metrics.complexities(source),
    }[key]()
    lines = []
    warnings = 0
    for node in nodes:
        value = values[node.lineno]
        marked = warning(value, limit)
        warnings += marked
        lines.append(
            f"  {key} {node.name}:{node.lineno} = {value} "
            f"(порог {limit}){' ПРЕДУПРЕЖДЕНИЕ' if marked else ''}"
        )
    return lines or [f"  {key}: нет функций"], warnings


def classes(tree, limit):
    lines = []
    warnings = 0
    for node in metrics.classes(tree):
        value = metrics.class_methods(node)
        marked = warning(value, limit)
        warnings += marked
        lines.append(
            f"  class_methods {node.name}:{node.lineno} = {value} "
            f"(порог {limit}){' ПРЕДУПРЕЖДЕНИЕ' if marked else ''}"
        )
    return lines or ["  class_methods: нет классов"], warnings


def literals(found, limit):
    marked = warning(len(found), limit)
    lines = [f"  none_count = {len(found)} (порог {limit}){' ПРЕДУПРЕЖДЕНИЕ' if marked else ''}"]
    for item in found:
        lines.append(
            f"  {item['path']}:{item['line']}:{item['column']} -> "
            f"модуль {item['module']} -> объект {item['object']} -> {item['reason']}"
        )
        lines.append(f"    -> {item['source'].strip()}")
    return lines, int(marked)


def depth(path, limit):
    value = metrics.annotation_depth(path)
    marked = warning(value, limit)
    return [f"  annotation_depth = {value} (порог {limit}){' ПРЕДУПРЕЖДЕНИЕ' if marked else ''}"], int(marked)


def volume(tree):
    value = metrics.halstead(tree)
    return [
        f"  halstead: n1={value['unique_operators']} n2={value['unique_operands']} "
        f"N1={value['operators']} N2={value['operands']} V={value['volume']:.2f}"
    ], 0


def index(source, tree, limit):
    value = metrics.maintainability(source, tree)
    marked = warning(value, limit, lower=True)
    return [f"  maintainability = {value:.2f} (минимум {limit:g}){' ПРЕДУПРЕЖДЕНИЕ' if marked else ''}"], int(marked)


def imports(source):
    entries = analysis.imports(source)
    return [
        f"  import {entry['module']}:{entry['line']} -> {entry['name']}"
        for entry in entries
    ] or ["  imports: нет импортов"], 0


def symbols(source):
    entries = analysis.symbols(source)
    return [
        f"  symbol {entry['name']}:{entry['line']} {entry['kind']} "
        f"вход=({entry['inputs']}) выход={entry['output']}"
        for entry in entries
    ] or ["  symbols: нет глобальных имён"], 0


def unused(path, root, found, limit):
    marked = warning(len(found), limit)
    lines = [f"  dead_code = {len(found)} (порог {limit}){' ПРЕДУПРЕЖДЕНИЕ' if marked else ''}"]
    for item in found:
        lines.append(
            f"  {name(path, root)}:{item.first_lineno}:1 -> {item.message} "
            f"({item.confidence}% уверенности)"
        )
    return lines, int(marked)


def report(path, root, source, tree, chosen, options, dead):
    calculate = {
        "function_lines": lambda: functions(source, tree, "function_lines", options.max_function_lines),
        "class_methods": lambda: classes(tree, options.max_class_methods),
        "cyclomatic": lambda: functions(source, tree, "cyclomatic", options.max_cyclomatic),
        "cognitive": lambda: functions(source, tree, "cognitive", options.max_cognitive),
        "halstead": lambda: volume(tree),
        "maintainability": lambda: index(source, tree, options.min_maintainability),
        "none_count": lambda: literals(
            none_analysis.find(source, tree, path, root if root.is_dir() else root.parent),
            options.max_none_count,
        ),
        "annotation_depth": lambda: depth(path, options.max_annotation_depth),
        "dead_code": lambda: unused(path, root, dead.get(path.resolve(), []), options.max_dead_code),
        "imports": lambda: imports(source),
        "symbols": lambda: symbols(source),
    }
    lines = []
    warnings = 0
    for key in chosen:
        entries, count = calculate[key]()
        lines.extend(entries)
        warnings += count
    return lines, warnings


def read(path):
    with tokenize.open(path) as stream:
        source = stream.read()
    return source, ast.parse(source, filename=str(path))


def candidates(paths):
    detector = vulture.Vulture()
    detector.scavenge([str(path) for path in paths])
    found = {}
    for item in detector.get_unused_code():
        found.setdefault(item.filename.resolve(), []).append(item)
    return found


def describe(chosen):
    print("Описание метрик:")
    for key in chosen:
        label, description, source = METRICS[key]
        print(f"  {key} — {label}: {description}\n    {source}")


def main(arguments=None):
    command = parser()
    options = command.parse_args(arguments)
    try:
        paths = analysis.paths(options.path)
        limits = config.load(options.path)
        limits.update({key: value for key in limits if (value := getattr(options, key)) is not None})
        config.validate(limits)
    except ValueError as error:
        print(f"ОШИБКА {error}")
        return 2
    for key, value in limits.items():
        setattr(options, key, value)
    if not paths:
        print(f"ОШИБКА Не найдено файлов Python: {options.path}")
        return 2
    return execute(paths, options)


def execute(paths, options):
    chosen = selection(options)
    sources = {}
    failures = {}
    for path in paths:
        try:
            sources[path] = read(path)
        except (OSError, UnicodeError, SyntaxError, tokenize.TokenError, LookupError) as error:
            failures[path] = error
    dead = candidates(sources) if "dead_code" in chosen and sources else {}
    warnings = 0
    for path in paths:
        print(name(path, options.path))
        if path in failures:
            error = failures[path]
            print(f"  ОШИБКА {type(error).__name__}: {error}")
            continue
        source, tree = sources[path]
        lines, count = report(path, options.path, source, tree, chosen, options, dead)
        print("\n".join(lines))
        warnings += count
    print(f"Итог: файлов {len(paths)}, предупреждений {warnings}, ошибок {len(failures)}")
    if options.verbose:
        describe(chosen)
    return 2 if failures else 0
