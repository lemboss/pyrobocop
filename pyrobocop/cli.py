"""Текстовый интерфейс статического анализатора."""

import argparse
import ast
import tokenize
from dataclasses import replace
from pathlib import Path

import vulture

from pyrobocop import (
    analysis,
    class_design,
    config,
    diagnostics,
    external_tools,
    history,
    metric_report,
    metrics,
    none_analysis,
    reconciliation,
    reports,
    strict_analysis,
    type_metrics,
)
from pyrobocop.metric_report import MetricResult

METRICS = {
    "function_lines": (
        "Строки функции",
        "NLOC функции по Lizard или SLOC по Radon при пропуске",
        (
            "https://github.com/terryyin/lizard "
            "https://radon.readthedocs.io/en/master/api.html"
        ),
    ),
    "class_methods": (
        "Методы класса",
        "Число методов класса по Radon",
        "https://radon.readthedocs.io/en/master/api.html",
    ),
    "cyclomatic": (
        "Цикломатическая сложность",
        "Сложность функции по Radon",
        "https://radon.readthedocs.io/en/master/api.html",
    ),
    "cognitive": (
        "Когнитивная сложность",
        "Оценка по complexipy или cognitive-complexity при повторном пропуске",
        (
            "https://complexipy.com/api-reference/ "
            "https://github.com/Melevir/cognitive_complexity"
        ),
    ),
    "halstead": (
        "Объём Холстеда",
        "Операторы, операнды и объём по Radon",
        "https://radon.readthedocs.io/en/master/api.html",
    ),
    "maintainability": (
        "Индекс сопровождаемости",
        "Индекс по Radon с учётом многострочных строк",
        "https://radon.readthedocs.io/en/master/api.html",
    ),
    "none_count": (
        "Источники None",
        "Явные и возможные места появления None в исходном коде",
        "https://docs.python.org/3/library/ast.html",
    ),
    "annotation_depth": (
        "Глубина аннотаций",
        "Максимальная вложенность по правилу TAE002",
        "https://pypi.org/project/flake8-annotations-complexity/",
    ),
    "dead_code": (
        "Неиспользуемый код",
        "Кандидаты на неиспользуемый или недостижимый код по Vulture",
        "https://github.com/jendrikseipp/vulture",
    ),
    "coverage": (
        "Покрытие",
        "Доли покрытых строк и ветвей из отчёта coverage.py",
        "https://coverage.readthedocs.io/en/latest/commands/cmd_json.html",
    ),
    "project_lines": (
        "Строки проекта",
        "Общее число строк, строк кода, комментариев и пустых строк по ccloc",
        "https://pypi.org/project/ccloc/",
    ),
    "type_errors": (
        "Ошибки типов",
        "Число ошибок файла в готовом JSON-отчёте mypy",
        "https://mypy.readthedocs.io/en/stable/command_line.html",
    ),
    "lcom4": (
        "Несвязность класса",
        "Компоненты графа методов",
        "https://www.aivosto.com/project/help/pm-oo-cohesion.html",
    ),
    "tcc": (
        "Прямая связность",
        "Доля напрямую связанных публичных методов",
        "https://www.aivosto.com/project/help/pm-oo-cohesion.html",
    ),
    "lcc": (
        "Косвенная связность",
        "Доля связанных путями публичных методов",
        "https://www.aivosto.com/project/help/pm-oo-cohesion.html",
    ),
    "mhf": (
        "Скрытие методов",
        "Доля методов с ведущим подчёркиванием",
        "https://www.aivosto.com/project/help/pm-oo-mood.html",
    ),
    "ahf": (
        "Скрытие атрибутов",
        "Доля атрибутов с ведущим подчёркиванием",
        "https://www.aivosto.com/project/help/pm-oo-mood.html",
    ),
    "dit": (
        "Глубина наследования",
        "Глубина в локальном графе классов",
        "https://www.aivosto.com/project/help/pm-oo-mood.html",
    ),
    "noc": (
        "Прямые потомки",
        "Число прямых потомков в проекте",
        "https://www.aivosto.com/project/help/pm-oo-mood.html",
    ),
    "annotated_functions": (
        "Аннотации функций",
        "Доля полностью аннотированных публичных функций",
        "https://typing.python.org/en/latest/reference/quality.html",
    ),
    "annotated_parameters": (
        "Аннотации параметров",
        "Доля явно аннотированных параметров публичных функций",
        "https://typing.python.org/en/latest/reference/quality.html",
    ),
    "any_count": (
        "Тип Any",
        "Явные и неявные появления Any",
        "https://typing.python.org/en/latest/reference/quality.html",
    ),
    "volatility": (
        "Изменчивость",
        "Частота и объём изменений по Git",
        "https://git-scm.com/docs/git-log",
    ),
    "mutation_coverage": (
        "Мутационное покрытие",
        "Доля убитых мутантов по готовому отчёту",
        "https://mutmut.readthedocs.io/en/latest/",
    ),
    "exact_clones": (
        "Точные клоны",
        "Доля строк файла в точных копиях",
        "https://jscpd.dev/reference/cli",
    ),
    "parametrized_clones": (
        "Параметризованные клоны",
        "Доля строк в копиях с изменёнными именами и литералами",
        "https://jscpd.dev/reference/cli",
    ),
    "gapped_clones": (
        "Клоны с пропусками",
        "Доля строк в объединённых фрагментах с пропусками",
        "https://jscpd.dev/reference/cli",
    ),
    "structural_clones": (
        "Структурные клоны",
        "Доля строк в сходных функциях и методах",
        "https://jscpd.dev/guides/similarity",
    ),
    "dead_comments": (
        "Закомментированный код",
        "Число находок Ruff ERA001",
        "https://docs.astral.sh/ruff/rules/commented-out-code/",
    ),
    "style": (
        "Стиль кода",
        "Формат Ruff и число нарушений правил E/W в пределах PEP 8",
        "https://peps.python.org/pep-0008/ https://docs.astral.sh/ruff/formatter/",
    ),
    "imports": (
        "Импорты",
        "Синтаксические объявления import и from import, включая локальные",
        "https://docs.python.org/3/library/ast.html#ast.Import",
    ),
    "symbols": (
        "Глобальные имена",
        "Определения верхнего уровня, аннотации входов и выхода функций",
        "https://docs.python.org/3/library/ast.html#ast.FunctionDef",
    ),
}


ANALYZER_URLS = {
    "ruff": "https://docs.astral.sh/ruff/rules/",
    "flake8": "https://flake8.pycqa.org/en/latest/",
    "wemake": "https://wemake-python-styleguide.readthedocs.io/",
    "pylint": "https://pylint.readthedocs.io/",
    "mypy": "https://mypy.readthedocs.io/en/stable/command_line.html",
    "pyright": "https://github.com/microsoft/pyright",
    "basedpyright": "https://docs.basedpyright.com/",
    "import_linter": "https://import-linter.readthedocs.io/",
    "tach": "https://docs.gauge.sh/",
    "semgrep": "https://semgrep.dev/docs/",
    "bandit": "https://bandit.readthedocs.io/",
    "codeql": "https://codeql.github.com/docs/",
    "debtmap": "https://iepathos.github.io/debtmap/",
    "pythonic_extractor": "https://zenodo.org/records/16537513",
}
ANALYZERS = {
    key: (f"Диагностика {key}", profile, ANALYZER_URLS[key])
    for key, profile in strict_analysis.PROFILES.items()
}
CHECKS = {**METRICS, **ANALYZERS}


def positive_int(value):
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("Ожидается положительное число")
    return number


def parser():
    command = argparse.ArgumentParser(
        prog="pyrobocop",
        description="Статические метрики качества проекта Python",
    )
    command.add_argument(
        "path",
        type=Path,
        help="Файл Python или директория для рекурсивного обхода",
    )
    command.add_argument(
        "--all",
        action="store_true",
        help="Запустить все метрики, перечни и строгие анализаторы (нужны конфиги Import Linter, Tach и Semgrep)",
    )
    command.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Добавить определения метрик и ссылки",
    )
    command.add_argument(
        "--coverage-report", type=Path, help="Готовый JSON-отчёт coverage.py"
    )
    command.add_argument(
        "--mypy-report", type=Path, help="Готовый JSON-отчёт mypy"
    )
    command.add_argument(
        "--mutation-report", type=Path, help="Готовый JSON-отчёт mutmut"
    )
    command.add_argument(
        "--analyzers", action="store_true",
        help="Запустить все строгие статические анализаторы (нужны конфиги Import Linter, Tach и Semgrep)",
    )
    command.add_argument(
        "--report-dir", type=Path,
        help="Сохранить метрики JSON и диагностику JSON, SARIF, CSV, HTML",
    )
    command.add_argument(
        "--analyzer-timeout", type=positive_int, default=600, metavar="SECONDS",
        help="Тайм-аут каждой команды строгого анализа (600 с)",
    )
    command.add_argument(
        "--import-linter-config", type=Path, metavar="FILE",
        help="Файл контрактов Import Linter (обязателен для --import-linter)",
    )
    command.add_argument(
        "--tach-config", type=Path, metavar="FILE",
        help="Файл границ модулей Tach (обязателен для --tach)",
    )
    command.add_argument(
        "--semgrep-config", action="append", default=[], metavar="PATH_OR_REGISTRY",
        help="Обязательный для --semgrep путь к правилам или Registry pack; повторяемый",
    )
    command.add_argument(
        "--codeql-suite", action="append", default=[], metavar="SUITE",
        help="Локальная query suite / pack CodeQL; повторяемый",
    )
    for key in CHECKS:
        command.add_argument(
            "--" + key.replace("_", "-"),
            action="store_true",
            help=CHECKS[key][0],
        )
    for key in config.DEFAULTS:
        command.add_argument(
            "--" + key.replace("_", "-"),
            type=float if key == "min_maintainability" else int,
            metavar="N",
        )
    return command


def selection(options):
    if options.all:
        return list(CHECKS)
    chosen = [
        key for key in CHECKS
        if getattr(options, key) or (options.analyzers and key in ANALYZERS)
    ]
    return chosen or [
        key for key in METRICS if key not in ("imports", "symbols", "style")
    ]


def validate_analyzer_configs(options):
    required = {"import_linter", "tach", "semgrep"}
    missing = [
        f"--{tool.replace('_', '-')}-config"
        for tool in selection(options)
        if tool in required and not getattr(options, f"{tool}_config")
    ]
    if missing:
        raise ValueError("Для выбранных анализаторов укажите " + ", ".join(missing))


def name(path, root):
    return path.name if root.is_file() else path.relative_to(root).as_posix()


def functions(source, tree, key, limit):
    nodes = metrics.functions(tree)
    values = {
        "function_lines": lambda: metrics.lengths(source),
        "cyclomatic": lambda: {
            node.lineno: metrics.cyclomatic(node) for node in nodes
        },
        "cognitive": lambda: metrics.complexities(source),
    }[key]()
    return node_thresholds(key, nodes, values, limit, "нет функций")


def classes(tree, limit):
    nodes = metrics.classes(tree)
    values = {node.lineno: metrics.class_methods(node) for node in nodes}
    return node_thresholds("class_methods", nodes, values, limit, "нет классов")


def node_thresholds(key, nodes, values, limit, empty):
    lines = []
    measurements = []
    findings = []
    for node in nodes:
        value = values[node.lineno]
        violations = metric_report.threshold(key, value, limit, name=node.name, line=node.lineno)
        findings.extend(violations)
        measurements.append({"name": node.name, "line": node.lineno, "value": value})
        lines.append(
            f"  {key} {node.name}:{node.lineno} = {value} "
            f"(порог {limit}){' ПРЕДУПРЕЖДЕНИЕ' if violations else ''}"
        )
    return MetricResult(lines or [f"  {key}: {empty}"], measurements, findings)


def literals(found, limit):
    count = sum(item.get("is_risk", True) for item in found)
    violations = metric_report.threshold("none_count", count, limit)
    lines = [
        (
            f"  none_count = {count} (порог {limit})"
            f"{' ПРЕДУПРЕЖДЕНИЕ' if violations else ''}"
        )
    ]
    for item in found:
        classification = "" if item.get("is_risk", True) else " [наблюдение]"
        lines.append(
            f"  {item['path']}:{item['line']}:{item['column']} -> "
            f"модуль {item['module']} -> "
            f"объект {item['object']} -> {item['reason']}{classification}"
        )
        lines.append(f"    -> {item['source'].strip()}")
    return MetricResult(lines, {"count": count, "total_count": len(found), "occurrences": found}, violations)


def depth(path, limit):
    value = metrics.annotation_depth(path)
    violations = metric_report.threshold("annotation_depth", value, limit)
    return MetricResult([
        (
            f"  annotation_depth = {value} (порог {limit})"
            f"{' ПРЕДУПРЕЖДЕНИЕ' if violations else ''}"
        )
    ], value, violations)


def volume(tree):
    value = metrics.halstead(tree)
    return MetricResult([
        (
            f"  halstead: n1={value['unique_operators']} "
            f"n2={value['unique_operands']} N1={value['operators']} "
            f"N2={value['operands']} V={value['volume']:.2f}"
        )
    ], value)


def index(source, tree, limit):
    value = metrics.maintainability(source, tree)
    violations = metric_report.threshold("maintainability", value, limit, lower=True)
    return MetricResult([
        (
            f"  maintainability = {value:.2f} (минимум {limit:g})"
            f"{' ПРЕДУПРЕЖДЕНИЕ' if violations else ''}"
        )
    ], value, violations)


def imports(source):
    entries = analysis.imports(source)
    return MetricResult([
        f"  import {entry['module']}:{entry['line']} -> {entry['name']}"
        for entry in entries
    ] or ["  imports: нет импортов"], entries)


def symbols(source):
    entries = analysis.symbols(source)
    return MetricResult([
        f"  symbol {entry['name']}:{entry['line']} {entry['kind']} "
        f"вход=({entry['inputs']}) выход={entry['output']}"
        for entry in entries
    ] or ["  symbols: нет глобальных имён"], entries)


def unused(path, root, found, limit):
    violations = metric_report.threshold("dead_code", len(found), limit)
    measurements = []
    lines = [
        (
            f"  dead_code = {len(found)} (порог {limit})"
            f"{' ПРЕДУПРЕЖДЕНИЕ' if violations else ''}"
        )
    ]
    for item in found:
        measurements.append({"line": item.first_lineno, "message": item.message,
                             "confidence": item.confidence})
        lines.append(
            f"  {name(path, root)}:{item.first_lineno}:1 -> {item.message} "
            f"({item.confidence}% уверенности)"
        )
    return MetricResult(lines, {"count": len(found), "candidates": measurements}, violations)


def coverage(path, root, report):
    if report is None:
        return MetricResult(["  coverage = нет данных"], None)
    value = reports.coverage(
        report, path, root if root.is_dir() else root.parent
    )
    if value == "нет данных":
        return MetricResult(["  coverage = нет данных"], None)
    return MetricResult([coverage_text("  coverage", value)], metric_report.optional_values(value))


def coverage_text(label, value):
    lines = (
        f"{value['lines']:.2f}%"
        if value["lines"] != "нет данных"
        else "нет данных"
    )
    branches = (
        f"{value['branches']:.2f}%"
        if value["branches"] != "нет данных"
        else "нет данных"
    )
    return f"{label}: lines={lines} branches={branches}"


def typing(path, root, report):
    if report is None:
        return MetricResult(["  type_errors = нет данных"], None)
    value = reports.types(report, path, root if root.is_dir() else root.parent)
    return MetricResult([f"  type_errors = {value}"], metric_report.available(value))


def design(tree, key, path, root, ancestry):
    lines = []
    measurements = []
    for node in metrics.classes(tree):
        value = (
            class_design.cohesion(node)
            if key in ("lcom4", "tcc", "lcc")
            else class_design.hiding(node)
            if key in ("mhf", "ahf")
            else ancestry[(name(path, root), node.lineno)]
        )
        note = " (частично)" if value.get("partial", False) else ""
        lines.append(f"  {key} {node.name}:{node.lineno} = {value[key]}{note}")
        measurements.append({"name": node.name, "line": node.lineno,
                             "value": metric_report.available(value[key]),
                             "partial": value.get("partial", False)})
    return MetricResult(lines or [f"  {key}: нет классов"], measurements)


def annotations(tree, key):
    values = type_metrics.annotations(tree)
    value = values[
        {
            "annotated_functions": "functions",
            "annotated_parameters": "parameters",
            "any_count": "any",
        }[key]
    ]
    if key == "any_count":
        return MetricResult([f"  any_count = {value} (неявных {values['implicit_any']})"],
                            {"count": value, "implicit_any": values["implicit_any"]})
    return MetricResult([
        f"  {key} = {value:.2f}%"
        if value != "нет данных"
        else f"  {key} = нет данных"
    ], metric_report.available(value))


def volatility(path):
    value = history.volatility(path)
    if value == "нет данных":
        return MetricResult(["  volatility = нет данных"], None)
    months = ", ".join(
        f"{month}:{count}" for month, count in value["months"].items()
    )
    return MetricResult([
        (
            f"  volatility = коммитов {value['commits']}, "
            f"изменённых строк {value['changed_lines']}, "
            f"период {value['first']}..{value['last']}, месяцы {months}"
        )
    ], value)


def clones(path, key, found):
    value = found.get(path, "нет данных")
    if value == "нет данных":
        return MetricResult([f"  {key} = нет данных"], None)
    name = {
        "exact_clones": "exact",
        "parametrized_clones": "renamed",
        "gapped_clones": "gap",
        "structural_clones": "ast",
    }[key]
    if value[name] == "нет данных":
        return MetricResult([f"  {key} = нет данных"], None)
    return MetricResult([f"  {key} = {value[name]:.2f}%"], value[name])


def comments(path, found):
    value = found.get(path, "нет данных")
    return MetricResult([f"  dead_comments = {value}"], metric_report.available(value))


def style(path, found):
    value = found[path]
    lines = [
        (
            f"  style: format={'да' if value['formatted'] else 'нет'} "
            f"pep8={len(value['violations'])}"
        )
    ]
    findings = []
    if not value["formatted"]:
        findings.append(diagnostics.Finding("style.format", "warning", "Требуется форматирование Ruff"))
    for item in value["violations"]:
        lines.append(
            f"  {item['location']['row']}:{item['location']['column']} "
            f"{item['code']} {item['message']}"
        )
        findings.append(diagnostics.Finding(
            f"style.{item['code']}", "warning", item["message"],
            line=item["location"]["row"], column=item["location"]["column"],
        ))
    return MetricResult(lines, value, findings)


def report(
    path,
    root,
    source,
    tree,
    chosen,
    options,
    dead,
    ancestry,
    copied,
    commented,
    styled,
):
    calculate = {
        "function_lines": lambda: functions(
            source, tree, "function_lines", options.max_function_lines
        ),
        "class_methods": lambda: classes(tree, options.max_class_methods),
        "cyclomatic": lambda: functions(
            source, tree, "cyclomatic", options.max_cyclomatic
        ),
        "cognitive": lambda: functions(
            source, tree, "cognitive", options.max_cognitive
        ),
        "halstead": lambda: volume(tree),
        "maintainability": lambda: index(
            source, tree, options.min_maintainability
        ),
        "none_count": lambda: literals(
            none_analysis.find(
                source, tree, path, root if root.is_dir() else root.parent
            ),
            options.max_none_count,
        ),
        "annotation_depth": lambda: depth(path, options.max_annotation_depth),
        "dead_code": lambda: unused(
            path, root, dead.get(path.resolve(), []), options.max_dead_code
        ),
        "coverage": lambda: coverage(path, root, options.coverage_report),
        "type_errors": lambda: typing(path, root, options.mypy_report),
        "lcom4": lambda: design(tree, "lcom4", path, root, ancestry),
        "tcc": lambda: design(tree, "tcc", path, root, ancestry),
        "lcc": lambda: design(tree, "lcc", path, root, ancestry),
        "mhf": lambda: design(tree, "mhf", path, root, ancestry),
        "ahf": lambda: design(tree, "ahf", path, root, ancestry),
        "dit": lambda: design(tree, "dit", path, root, ancestry),
        "noc": lambda: design(tree, "noc", path, root, ancestry),
        "annotated_functions": lambda: annotations(
            tree, "annotated_functions"
        ),
        "annotated_parameters": lambda: annotations(
            tree, "annotated_parameters"
        ),
        "any_count": lambda: annotations(tree, "any_count"),
        "volatility": lambda: volatility(path),
        "exact_clones": lambda: clones(path, "exact_clones", copied),
        "parametrized_clones": lambda: clones(
            path, "parametrized_clones", copied
        ),
        "gapped_clones": lambda: clones(path, "gapped_clones", copied),
        "structural_clones": lambda: clones(path, "structural_clones", copied),
        "dead_comments": lambda: comments(path, commented),
        "style": lambda: style(path, styled),
        "imports": lambda: imports(source),
        "symbols": lambda: symbols(source),
    }
    return {
        key: calculate[key]()
        for key in chosen if key not in ("mutation_coverage", "project_lines")
    }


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
        label, description, source = CHECKS[key]
        print(f"  {key} — {label}: {description}\n    {source}")


def main(arguments=None):
    command = parser()
    options = command.parse_args(arguments)
    try:
        validate_analyzer_configs(options)
        paths = analysis.paths(options.path)
        limits = config.load(options.path)
        limits.update(
            {
                key: value
                for key in limits
                if (value := getattr(options, key)) is not None
            }
        )
        config.validate(limits)
    except ValueError as error:
        print(f"ОШИБКА {error}")
        return 2
    for key, value in limits.items():
        setattr(options, key, value)
    if not paths:
        print(f"ОШИБКА Не найдено файлов Python: {options.path}")
        return 2
    try:
        return execute(paths, options)
    except ValueError as error:
        print(f"ОШИБКА {error}")
        return 2


def execute(paths, options):
    selected = selection(options)
    chosen = [key for key in selected if key in METRICS]
    sources = {}
    failures = {}
    for path in paths:
        try:
            sources[path] = read(path)
        except (
            OSError,
            UnicodeError,
            SyntaxError,
            tokenize.TokenError,
            LookupError,
        ) as error:
            failures[path] = error
    dead = candidates(sources) if "dead_code" in chosen and sources else {}
    copied = (
        external_tools.clones(
            {path: source for path, (source, _) in sources.items()}
        )
        if any(
            key in chosen
            for key in (
                "exact_clones",
                "parametrized_clones",
                "gapped_clones",
                "structural_clones",
            )
        )
        else {}
    )
    commented = (
        external_tools.comments(list(sources))
        if "dead_comments" in chosen
        else {}
    )
    styled = external_tools.style(list(sources)) if "style" in chosen else {}
    ancestry = (
        class_design.inheritance(
            {
                name(path, options.path): tree
                for path, (_, tree) in sources.items()
            }
        )
        if any(key in chosen for key in ("dit", "noc"))
        else {}
    )
    metric_files = []
    metric_findings = []
    project_values = {}
    for path in paths:
        filename = name(path, options.path)
        print(filename)
        if path in failures:
            error = failures[path]
            detail = f"{type(error).__name__}: {error}"
            print(f"  ОШИБКА {detail}")
            metric_files.append({"file": filename, "status": "error",
                                 "detail": detail, "metrics": {}})
            continue
        source, tree = sources[path]
        results = report(
            path,
            options.path,
            source,
            tree,
            chosen,
            options,
            dead,
            ancestry,
            copied,
            commented,
            styled,
        )
        lines = [line for result in results.values() for line in result.lines]
        if lines:
            print("\n".join(lines))
        if options.report_dir:
            metric_files.append({
                "file": filename, "status": "ok",
                "metrics": {key: result.value for key, result in results.items()},
            })
        metric_findings.extend(
            replace(item, file=filename)
            for result in results.values() for item in result.findings
        )
    if "coverage" in chosen:
        value = (
            reports.coverage_total(
                options.coverage_report,
                paths,
                options.path if options.path.is_dir() else options.path.parent,
            )
            if options.coverage_report
            else "нет данных"
        )
        label = (
            "coverage_total = нет данных"
            if value == "нет данных"
            else coverage_text("coverage_total", value)
        )
        print(f"{label} (порог строк {options.min_coverage}%)")
        project_values["coverage_total"] = metric_report.optional_values(value)
        if (
            value != "нет данных"
            and value["num_statements"]
            and value["covered_lines"] * 100
            < value["num_statements"] * options.min_coverage
        ):
            metric_findings.append(
                diagnostics.Finding(
                    "metric.coverage", "warning",
                    f"Покрыто {value['covered_lines']} из "
                    f"{value['num_statements']} исполняемых строк, "
                    f"порог {options.min_coverage}%",
                    properties={
                        "value": value["lines"],
                        "threshold": options.min_coverage,
                        "limitKind": "min",
                    },
                )
            )
    if "project_lines" in chosen:
        value = metrics.project_lines(options.path, paths)
        print(
            f"project_lines: files={value['files']} lines={value['lines']} "
            f"code={value['code']} comment={value['comment']} "
            f"blank={value['blank']}"
        )
        project_values["project_lines"] = value
    if "mutation_coverage" in chosen:
        value = (
            reports.mutations(options.mutation_report)
            if options.mutation_report
            else "нет данных"
        )
        if value == "нет данных":
            print("mutation_coverage = нет данных")
            project_values["mutation_coverage"] = None
        else:
            coverage = (
                f"{value['coverage']:.2f}%"
                if value["coverage"] != "нет данных"
                else "нет данных"
            )
            print(
                f"mutation_coverage = {coverage} "
                f"(убито {value['killed']}, выжило {value['survived']}, "
                f"без тестов {value['no_tests']})"
            )
            project_values["mutation_coverage"] = metric_report.optional_values(value)
    analyzer_reports = []
    for key in selected:
        if key not in ANALYZERS:
            continue
        result = strict_analysis.analyze(key, list(sources), options.path, options)
        analyzer_reports.append(result)
        diagnostics.render(result, details=options.verbose, original=True)
    incomplete = sum(
        item.status in strict_analysis.INCOMPLETE for item in analyzer_reports
    )
    all_reports = list(analyzer_reports)
    if chosen or failures:
        details = "\n".join(
            f"{item['file']}: {item['detail']}"
            for item in metric_files if item["status"] == "error"
        )
        root = options.path if options.path.is_dir() else options.path.parent
        all_reports.insert(0, diagnostics.Report(
            "pyrobocop", "error" if failures else "ok",
            ", ".join(chosen) or "чтение исходников", metric_findings, details, root=root,
        ))
    resolved = reconciliation.resolve(all_reports, options)
    summary = resolved.summary()
    if analyzer_reports:
        print("\nЕдиная диагностика (strict-compatible):")
        diagnostics.render(resolved.report)
    if options.report_dir:
        try:
            metric_document = {
                "selected": chosen,
                "thresholds": {key: getattr(options, key) for key in config.DEFAULTS},
                "files": metric_files,
                "project": project_values,
            }
            diagnostics.save(
                all_reports, options.report_dir, resolved=resolved,
                metrics=metric_document,
            )
            if chosen:
                diagnostics.dump(options.report_dir / "metrics.json", metric_document)
        except OSError as error:
            print(f"ОШИБКА сохранения отчётов: {error}")
            incomplete += 1
    if analyzer_reports:
        print(f"Неполных проверок анализаторов: {incomplete}")
        print(f"Code Perfumes: {summary['perfume_count']}; "
              f"спорных: {summary['contested_perfume_count']}; "
              f"наблюдений: {summary['observation_count']}")
    print(f"Исходных замечаний: {summary['raw_warning_count']}; "
          f"объединено повторов: {summary['duplicate_warning_count']}; "
          f"исключено политикой: {summary['excluded_warning_count']}")
    if summary["measurement_disagreement_count"]:
        print(f"Расхождений оценок сложности: {summary['measurement_disagreement_count']}")
    print(
        f"Итог: файлов {len(paths)}, предупреждений {summary['warning_count']}, "
        f"ошибок {len(failures) + incomplete}"
    )
    if options.verbose:
        describe(selected)
    return 2 if failures or incomplete else 0
