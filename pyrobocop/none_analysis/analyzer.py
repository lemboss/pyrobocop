"""Поиск явных и возможных значений None по синтаксическому дереву."""

import ast


def find(source, tree, path, root):
    relative = path.relative_to(root)
    parts = relative.with_suffix("").parts
    module = ".".join(parts[:-1] if parts[-1] == "__init__" and len(parts) > 1 else parts)
    lines = source.split("\n")
    found = []
    exemptions = intentional_none(tree)
    for node, name, category, reason in occurrences(tree, module):
        line = lines[node.lineno - 1].removesuffix("\r")
        column = len(line.encode()[:node.col_offset].decode()) + 1
        exemption = exemptions.get(id(node), "")
        found.append({
            "path": relative.as_posix(),
            "line": node.lineno,
            "column": column,
            "module": module,
            "object": name,
            "category": category,
            "reason": reason,
            "is_risk": not exemption,
            "exemption": exemption,
            "source": line,
        })
    return sorted(found, key=lambda item: (item["line"], item["column"]))


def declared_void(node):
    return isinstance(node, ast.Constant) and (
        node.value is None or node.value == "None"
    )


def intentional_none(tree):
    """Аннотации, проверки is None и намеренные void-возвраты — наблюдения."""
    exemptions = {}

    def visit(node, void=False):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            void = declared_void(node.returns)
            if void:
                exemptions[id(node)] = "declared_void"
        elif isinstance(node, (ast.ClassDef, ast.Lambda)):
            void = False

        annotations = []
        if isinstance(node, (ast.arg, ast.AnnAssign)):
            annotations.append(node.annotation)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            annotations.append(node.returns)
        for annotation in annotations:
            if annotation is not None:
                for part in ast.walk(annotation):
                    if isinstance(part, ast.Constant) and part.value is None:
                        exemptions[id(part)] = "type_annotation"

        if isinstance(node, ast.Return) and void:
            if node.value is None:
                exemptions[id(node)] = "declared_void"
            elif isinstance(node.value, ast.Constant) and node.value.value is None:
                exemptions[id(node.value)] = "declared_void"

        if isinstance(node, ast.Compare):
            operands = [node.left, *node.comparators]
            for left, op, right in zip(operands, node.ops, operands[1:]):
                if isinstance(op, (ast.Is, ast.IsNot)):
                    for part in (left, right):
                        if isinstance(part, ast.Constant) and part.value is None:
                            exemptions[id(part)] = "identity_check"

        for child in ast.iter_child_nodes(node):
            visit(child, void)

    visit(tree)
    return exemptions


def occurrences(node, name):
    if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
        name = f"{name}.{node.name}"
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        if not generator(node.body) and "next" in exits(node.body):
            yield node, name, "fallthrough", "Функция может завершиться без return"
    if isinstance(node, ast.Constant) and node.value is None:
        yield node, name, "explicit", "Явный литерал None"
    if isinstance(node, ast.Return) and node.value is None:
        yield node, name, "bare_return", "Пустой return возвращает None"
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr == "get" and len(node.args) == 1 and not node.keywords:
            if not isinstance(node.args[0], ast.Starred):
                yield node, name, "get", "Вызов get без значения по умолчанию может вернуть None"
    for child in ast.iter_child_nodes(node):
        yield from occurrences(child, name)


def generator(body):
    pending = list(body)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.Yield, ast.YieldFrom)):
            return True
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            pending.extend(ast.iter_child_nodes(node))
    return False


def exits(body):
    paths = {"next"}
    for node in body:
        if "next" not in paths:
            break
        paths.remove("next")
        paths.update(branches(node))
    return paths


def branches(node):
    if isinstance(node, ast.Return):
        return {"return"}
    if isinstance(node, ast.Raise):
        return {"raise"}
    if isinstance(node, ast.Break):
        return {"break"}
    if isinstance(node, ast.Continue):
        return {"continue"}
    if isinstance(node, ast.If):
        if isinstance(node.test, ast.Constant):
            return exits(node.body if node.test.value else node.orelse)
        return exits(node.body) | exits(node.orelse)
    if isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
        return loop(node)
    if isinstance(node, (ast.With, ast.AsyncWith)):
        paths = exits(node.body)
        if "raise" in paths:
            paths.add("next")
        return paths
    if isinstance(node, ast.Match):
        return cases(node)
    if isinstance(node, (ast.Try, getattr(ast, "TryStar", ast.Try))):
        return attempt(node)
    return {"next"}


def loop(node):
    paths = exits(node.body)
    if isinstance(node, ast.While) and isinstance(node.test, ast.Constant):
        if not node.test.value:
            return exits(node.orelse)
        result = set()
    else:
        result = exits(node.orelse)
    if "break" in paths:
        result.add("next")
    return result | (paths & {"return", "raise"})


def cases(node):
    paths = set()
    for case in node.cases:
        paths.update(exits(case.body))
        if case.guard is None and isinstance(case.pattern, ast.MatchAs) and case.pattern.pattern is None:
            return paths
    return paths | {"next"}


def attempt(node):
    paths = exits(node.body)
    if "next" in paths:
        paths.remove("next")
        paths.update(exits(node.orelse))
    for handler in node.handlers:
        paths.update(exits(handler.body))
    final = exits(node.finalbody)
    if "next" in final:
        return paths | (final - {"next"})
    return final
