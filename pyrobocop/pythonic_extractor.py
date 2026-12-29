"""Локальная реализация каталога PythonicExtractor (не upstream-пакет).

Источник каталога: Festa et al., Pythonic vs Refactorable Pythonic,
таблицы 3 и 6; https://zenodo.org/records/16537513.
"""

import ast
import tokenize
from collections import Counter
from dataclasses import asdict

from pyrobocop.diagnostics import Finding, relative

RULES = {
    "PE001": "Присваивание нескольким целям",
    "PE002": "Распаковка позиционных аргументов при вызове",
    "PE003": "List comprehension",
    "PE004": "Dict comprehension",
    "PE005": "Set comprehension",
    "PE006": "Прямая проверка истинности",
    "PE007": "Цепочка сравнений",
    "PE008": "Распаковка нескольких целей цикла",
    "PE009": "For-else",
}


def multiple_targets(target):
    return isinstance(target, (ast.Tuple, ast.List)) and len(target.elts) > 1


def truth_test(node):
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return truth_test(node.operand)
    if isinstance(node, ast.BoolOp):
        return all(truth_test(value) for value in node.values)
    return isinstance(node, (ast.Name, ast.Attribute, ast.Subscript, ast.Call))


def matched_rules(node):
    if isinstance(node, ast.Assign):
        if len(node.targets) > 1 or any(map(multiple_targets, node.targets)):
            yield "PE001"
    if isinstance(node, ast.Call) and any(
        isinstance(arg, ast.Starred) for arg in node.args
    ):
        yield "PE002"
    if isinstance(node, ast.ListComp):
        yield "PE003"
    if isinstance(node, ast.DictComp):
        yield "PE004"
    if isinstance(node, ast.SetComp):
        yield "PE005"
    if isinstance(node, ast.If) and truth_test(node.test):
        yield "PE006"
    if isinstance(node, ast.Compare) and len(node.ops) > 1:
        yield "PE007"
    if isinstance(node, (ast.For, ast.AsyncFor)):
        if multiple_targets(node.target):
            yield "PE008"
        if node.orelse:
            yield "PE009"


def loop_has_break(body):
    """Ищем break именно этого цикла, без анализа достижимости."""
    pending = list(body)
    while pending:
        node = pending.pop()
        if isinstance(node, ast.Break):
            return True
        if isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
            # break в else вложенного цикла может относиться к внешнему.
            pending.extend(node.orelse)
        elif not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            pending.extend(ast.iter_child_nodes(node))
    return False


def properties(node, rule):
    result = {"category": "code_perfume", "evidence": "syntax"}
    if rule == "PE009":
        result.update(
            loop_has_break=loop_has_break(node.body),
            else_start=node.body[-1].end_lineno + 1,
            else_end=node.orelse[0].lineno,
        )
    return result


def extract(source, filename):
    tree = ast.parse(source, filename=filename)
    # AST использует смещения в байтах UTF-8; отчёты — колонки в символах.
    lines = source.split("\n")
    findings = []
    for node in ast.walk(tree):
        for rule in matched_rules(node):
            prefix = lines[node.lineno - 1].encode("utf-8")[:node.col_offset]
            findings.append(Finding(
                f"pythonic.{rule}", "none", RULES[rule], filename,
                node.lineno, len(prefix.decode("utf-8")) + 1,
                properties(node, rule),
                kind="informational",
            ))
    return sorted(findings, key=lambda item: (item.line, item.column, item.rule))


def analyze(paths, root):
    findings, errors = [], []
    files = []
    for path in sorted(paths):
        filename = relative(path, root)
        try:
            with tokenize.open(path) as stream:
                matches = extract(stream.read(), filename)
        except (OSError, ValueError, SyntaxError, LookupError, tokenize.TokenError) as error:
            errors.append(f"{filename}: {error}")
            continue
        findings.extend(matches)
        counts = Counter(item.rule for item in matches)
        files.append({
            "file": filename,
            "by_rule": {f"pythonic.{rule}": counts[f"pythonic.{rule}"] for rule in RULES},
        })
    data = {
        "implementation": "pyrobocop-local-ast",
        "source": "https://zenodo.org/records/16537513",
        "rules": {f"pythonic.{rule}": message for rule, message in RULES.items()},
        "files": files,
        "results": [asdict(item) for item in findings],
        "errors": errors,
    }
    return findings, data, "error" if errors else "ok", "\n".join(errors)
