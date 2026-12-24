"""Подсчёт аннотаций публичных функций и появлений Any."""

import ast

from pyrobocop import class_design


FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def public(tree):
    found = []
    for node in tree.body:
        if isinstance(node, FUNCTIONS) and not node.name.startswith("_"):
            found.append((node, False))
        elif isinstance(node, ast.ClassDef):
            found.extend(
                (item, True)
                for item in class_design.methods(node)
                if not item.name.startswith("_")
            )
    return found


def parameters(node, method):
    values = node.args.posonlyargs + node.args.args
    if method and not any(
        isinstance(item, ast.Name) and item.id == "staticmethod"
        for item in node.decorator_list
    ):
        values = values[1:]
    values += node.args.kwonlyargs
    return values + [
        item
        for item in (node.args.vararg, node.args.kwarg)
        if item is not None
    ]


def explicit(tree):
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.arg) and node.annotation is not None:
            found.append(node.annotation)
        elif isinstance(node, FUNCTIONS) and node.returns is not None:
            found.append(node.returns)
        elif isinstance(node, ast.AnnAssign):
            found.append(node.annotation)
    return sum(
        isinstance(item, ast.Name)
        and item.id == "Any"
        or isinstance(item, ast.Attribute)
        and item.attr == "Any"
        and isinstance(item.value, ast.Name)
        and item.value.id == "typing"
        for entry in found
        for item in ast.walk(entry)
    )


def annotations(tree):
    found = public(tree)
    slots = [parameters(node, method) for node, method in found]
    total = sum(len(items) for items in slots)
    annotated = sum(
        item.annotation is not None for items in slots for item in items
    )
    implicit = (
        sum(node.returns is None for node, _ in found) + total - annotated
    )
    complete = sum(
        node.returns is not None
        and all(item.annotation is not None for item in items)
        for (node, _), items in zip(found, slots)
    )
    return {
        "functions": round(complete * 100 / len(found), 2)
        if found
        else "нет данных",
        "parameters": round(annotated * 100 / total, 2)
        if total
        else "нет данных",
        "any": explicit(tree) + implicit,
        "implicit_any": implicit,
    }
