"""Статические показатели связности, скрытия и наследования классов."""

import ast
from itertools import combinations


FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def methods(node):
    found = []
    stack = list(reversed(node.body))
    while stack:
        item = stack.pop()
        if isinstance(item, FUNCTIONS):
            found.append(item)
        elif not isinstance(item, ast.ClassDef):
            stack.extend(
                reversed(
                    [
                        child
                        for child in ast.iter_child_nodes(item)
                        if isinstance(child, ast.stmt)
                    ]
                )
            )
    return found


def special(name):
    return name.startswith("__") and name.endswith("__")


def instance(node):
    return (
        not special(node.name)
        and bool(node.args.posonlyargs + node.args.args)
        and not any(
            isinstance(item, ast.Name)
            and item.id in ("staticmethod", "classmethod")
            for item in node.decorator_list
        )
    )


def body(node):
    stack = list(reversed(node.body))
    while stack:
        item = stack.pop()
        if isinstance(item, (ast.ClassDef, *FUNCTIONS)):
            continue
        yield item
        stack.extend(reversed(list(ast.iter_child_nodes(item))))


def usage(node):
    receiver = (node.args.posonlyargs + node.args.args)[0].arg
    found = list(body(node))
    invoked = {
        id(item.func): item.func.attr
        for item in found
        if isinstance(item, ast.Call)
        and isinstance(item.func, ast.Attribute)
        and isinstance(item.func.value, ast.Name)
        and item.func.value.id == receiver
    }
    attributes = {
        item.attr
        for item in found
        if isinstance(item, ast.Attribute)
        and isinstance(item.value, ast.Name)
        and item.value.id == receiver
        and id(item) not in invoked
    }
    dynamic = any(
        isinstance(item, ast.Call)
        and isinstance(item.func, ast.Name)
        and item.func.id in ("getattr", "setattr", "delattr")
        and item.args
        and isinstance(item.args[0], ast.Name)
        and item.args[0].id == receiver
        for item in found
    )
    return attributes, set(invoked.values()), dynamic


def graph(nodes):
    names = {node.name for node in nodes}
    usage_by_method = [usage(node) for node in nodes]
    edges = {index: set() for index in range(len(nodes))}
    for left, right in combinations(range(len(nodes)), 2):
        first = usage_by_method[left]
        second = usage_by_method[right]
        if (
            first[0] & second[0]
            or nodes[right].name in first[1]
            or nodes[left].name in second[1]
        ):
            edges[left].add(right)
            edges[right].add(left)
    partial = any(item[2] or item[1] - names for item in usage_by_method)
    return edges, partial


def reach(edges, start):
    seen = {start}
    stack = [start]
    while stack:
        stack.extend(edges[stack.pop()] - seen)
        seen.update(stack)
    return seen


def cohesion(node):
    nodes = [item for item in methods(node) if instance(item)]
    if not nodes:
        return {
            "lcom4": "нет данных",
            "tcc": "нет данных",
            "lcc": "нет данных",
            "partial": False,
        }
    edges, partial = graph(nodes)
    unseen = set(edges)
    groups = 0
    while unseen:
        unseen -= reach(edges, next(iter(unseen)))
        groups += 1
    public = [
        index
        for index, item in enumerate(nodes)
        if not item.name.startswith("_")
    ]
    pairs = list(combinations(public, 2))
    if not pairs:
        return {
            "lcom4": groups,
            "tcc": "нет данных",
            "lcc": "нет данных",
            "partial": partial,
        }
    return {
        "lcom4": groups,
        "tcc": round(
            sum(right in edges[left] for left, right in pairs) / len(pairs), 2
        ),
        "lcc": round(
            sum(right in reach(edges, left) for left, right in pairs)
            / len(pairs),
            2,
        ),
        "partial": partial,
    }


def hiding(node):
    declared = [item.name for item in methods(node) if not special(item.name)]
    attributes = set()
    for item in node.body:
        if isinstance(item, ast.Assign):
            attributes.update(
                target.id
                for target in item.targets
                if isinstance(target, ast.Name)
            )
        elif isinstance(item, ast.AnnAssign) and isinstance(
            item.target, ast.Name
        ):
            attributes.add(item.target.id)
    for item in methods(node):
        if instance(item):
            receiver = (item.args.posonlyargs + item.args.args)[0].arg
            attributes.update(
                entry.attr
                for entry in body(item)
                if isinstance(entry, ast.Attribute)
                and isinstance(entry.ctx, (ast.Store, ast.Del))
                and isinstance(entry.value, ast.Name)
                and entry.value.id == receiver
            )
    attributes = {name for name in attributes if not special(name)}
    return {
        "mhf": round(
            sum(name.startswith("_") for name in declared) / len(declared), 2
        )
        if declared
        else "нет данных",
        "ahf": round(
            sum(name.startswith("_") for name in attributes) / len(attributes),
            2,
        )
        if attributes
        else "нет данных",
    }


def imported(name, path, trees):
    for node in trees[path].body:
        if isinstance(node, ast.ImportFrom) and node.level == 0:
            for alias in node.names:
                if (alias.asname or alias.name) == name:
                    return f"{node.module.replace('.', '/')}.py", alias.name
    return "", ""


def parent(base, path, trees, classes):
    if not isinstance(base, ast.Name):
        return []
    local = [
        key
        for key, node in classes.items()
        if key[0] == path and node.name == base.id
    ]
    if local:
        return local
    source, name = imported(base.id, path, trees)
    return [
        key
        for key, node in classes.items()
        if key[0] == source and node.name == name
    ]


def inheritance(trees):
    classes = {
        (path, node.lineno): node
        for path, tree in trees.items()
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef)
    }
    parents = {}
    uncertain = {}
    for key, node in classes.items():
        parents[key] = []
        uncertain[key] = False
        for base in node.bases:
            if isinstance(base, ast.Name) and base.id == "object":
                continue
            matches = parent(base, key[0], trees, classes)
            if len(matches) == 1:
                parents[key].append(matches[0])
            else:
                uncertain[key] = True
    children = {key: 0 for key in classes}
    for entries in parents.values():
        for entry in entries:
            children[entry] += 1

    def depth(key, seen):
        if key in seen:
            return 0, True
        values = [depth(parent, seen | {key}) for parent in parents[key]]
        height = max((value for value, _ in values), default=-1) + 1
        if uncertain[key]:
            height = max(height, 1)
        return height, uncertain[key] or any(partial for _, partial in values)

    return {
        key: {
            "dit": depth(key, set())[0],
            "noc": children[key],
            "partial": depth(key, set())[1],
        }
        for key in classes
    }
