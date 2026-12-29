"""Текстовый интерфейс статического анализатора."""

import argparse
import ast
import tokenize
from pathlib import Path

import vulture

from pyrobocop import (
    analysis,
    class_design,
    config,
    external_tools,
    history,
    metrics,
    none_analysis,
    reports,
    type_metrics,
)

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
    "pylint": (
        "Диагностика Pylint",
        "Число и расположение сообщений Pylint",
        "https://pylint.readthedocs.io/en/stable/user_guide/usage/output.html",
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
        help="Показать все доступные метрики и перечни",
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
    for key in METRICS:
        command.add_argument(
            "--" + key.replace("_", "-"),
            action="store_true",
            help=METRICS[key][0],
        )
    for key in config.DEFAULTS:
        command.add_argument(
            "--" + key.replace("_", "-"),
            type=float if key == "min_maintainability" else int,
            metavar="N",
        )
    return command


def selection(options):
    chosen = [key for key in METRICS if getattr(options, key)]
    optional = ("style", "pylint")
    return (
        [key for key in METRICS if key not in optional or key in chosen]
        if options.all
        else chosen
        or [
            key
            for key in METRICS
            if key not in ("imports", "symbols", *optional)
        ]
    )


def warning(value, limit, lower=False):
    return value < limit if lower else value > limit


def name(path, root):
    return path.name if root.is_file() else str(path.relative_to(root))


def functions(source, tree, key, limit):
    nodes = metrics.functions(tree)
    values = {
        "function_lines": lambda: metrics.lengths(source),
        "cyclomatic": lambda: {
            node.lineno: metrics.cyclomatic(node) for node in nodes
        },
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
    lines = [
        (
            f"  none_count = {len(found)} (порог {limit})"
            f"{' ПРЕДУПРЕЖДЕНИЕ' if marked else ''}"
        )
    ]
    for item in found:
        lines.append(
            f"  {item['path']}:{item['line']}:{item['column']} -> "
            f"модуль {item['module']} -> "
            f"объект {item['object']} -> {item['reason']}"
        )
        lines.append(f"    -> {item['source'].strip()}")
    return lines, int(marked)


def depth(path, limit):
    value = metrics.annotation_depth(path)
    marked = warning(value, limit)
    return [
        (
            f"  annotation_depth = {value} (порог {limit})"
            f"{' ПРЕДУПРЕЖДЕНИЕ' if marked else ''}"
        )
    ], int(marked)


def volume(tree):
    value = metrics.halstead(tree)
    return [
        (
            f"  halstead: n1={value['unique_operators']} "
            f"n2={value['unique_operands']} N1={value['operators']} "
            f"N2={value['operands']} V={value['volume']:.2f}"
        )
    ], 0


def index(source, tree, limit):
    value = metrics.maintainability(source, tree)
    marked = warning(value, limit, lower=True)
    return [
        (
            f"  maintainability = {value:.2f} (минимум {limit:g})"
            f"{' ПРЕДУПРЕЖДЕНИЕ' if marked else ''}"
        )
    ], int(marked)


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
    lines = [
        (
            f"  dead_code = {len(found)} (порог {limit})"
            f"{' ПРЕДУПРЕЖДЕНИЕ' if marked else ''}"
        )
    ]
    for item in found:
        lines.append(
            f"  {name(path, root)}:{item.first_lineno}:1 -> {item.message} "
            f"({item.confidence}% уверенности)"
        )
    return lines, int(marked)


def coverage(path, root, report):
    if report is None:
        return ["  coverage = нет данных"], 0
    value = reports.coverage(
        report, path, root if root.is_dir() else root.parent
    )
    if value == "нет данных":
        return ["  coverage = нет данных"], 0
    return [coverage_text("  coverage", value)], 0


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
        return ["  type_errors = нет данных"], 0
    value = reports.types(report, path, root if root.is_dir() else root.parent)
    return [f"  type_errors = {value}"], 0


def design(tree, key, path, root, ancestry):
    lines = []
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
    return lines or [f"  {key}: нет классов"], 0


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
        return [f"  any_count = {value} (неявных {values['implicit_any']})"], 0
    return [
        f"  {key} = {value:.2f}%"
        if value != "нет данных"
        else f"  {key} = нет данных"
    ], 0


def volatility(path):
    value = history.volatility(path)
    if value == "нет данных":
        return ["  volatility = нет данных"], 0
    months = ", ".join(
        f"{month}:{count}" for month, count in value["months"].items()
    )
    return [
        (
            f"  volatility = коммитов {value['commits']}, "
            f"изменённых строк {value['changed_lines']}, "
            f"период {value['first']}..{value['last']}, месяцы {months}"
        )
    ], 0


def clones(path, key, found):
    value = found.get(path, "нет данных")
    if value == "нет данных":
        return [f"  {key} = нет данных"], 0
    name = {
        "exact_clones": "exact",
        "parametrized_clones": "renamed",
        "gapped_clones": "gap",
        "structural_clones": "ast",
    }[key]
    if value[name] == "нет данных":
        return [f"  {key} = нет данных"], 0
    return [f"  {key} = {value[name]:.2f}%"], 0


def comments(path, found):
    return [f"  dead_comments = {found.get(path, 'нет данных')}"], 0


def style(path, found):
    value = found[path]
    lines = [
        (
            f"  style: format={'да' if value['formatted'] else 'нет'} "
            f"pep8={len(value['violations'])}"
        )
    ]
    for item in value["violations"]:
        lines.append(
            f"  {item['location']['row']}:{item['location']['column']} "
            f"{item['code']} {item['message']}"
        )
    return lines, int(not value["formatted"]) + len(value["violations"])


def pylint(path, found):
    items = found[path]
    lines = [f"  pylint = {len(items)}"]
    for item in items:
        lines.append(
            f"  {item['line']}:{item['column'] + 1} "
            f"{item['message-id']} {item['message']}"
        )
    return lines, len(items)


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
    linted,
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
        "pylint": lambda: pylint(path, linted),
        "imports": lambda: imports(source),
        "symbols": lambda: symbols(source),
    }
    lines = []
    warnings = 0
    for key in chosen:
        if key == "mutation_coverage":
            continue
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
    chosen = selection(options)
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
    linted = external_tools.pylint(list(sources)) if "pylint" in chosen else {}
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
    warnings = 0
    for path in paths:
        print(name(path, options.path))
        if path in failures:
            error = failures[path]
            print(f"  ОШИБКА {type(error).__name__}: {error}")
            continue
        source, tree = sources[path]
        lines, count = report(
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
            linted,
        )
        if lines:
            print("\n".join(lines))
        warnings += count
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
        print(
            "coverage_total = нет данных"
            if value == "нет данных"
            else coverage_text("coverage_total", value)
        )
    if "mutation_coverage" in chosen:
        value = (
            reports.mutations(options.mutation_report)
            if options.mutation_report
            else "нет данных"
        )
        if value == "нет данных":
            print("mutation_coverage = нет данных")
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
    print(
        f"Итог: файлов {len(paths)}, предупреждений {warnings}, "
        f"ошибок {len(failures)}"
    )
    if options.verbose:
        describe(chosen)
    return 2 if failures else 0
