"""Поиск исходников и синтаксическое описание объектов."""

import ast

EXCLUDED = {
    ".git", ".venv", "venv", "__pycache__", ".mypy_cache", ".pytest_cache", "build",
}


def paths(path):
    if path.is_file():
        if path.suffix != ".py":
            raise ValueError(f"Ожидался файл Python: {path}")
        return [path]
    if not path.is_dir():
        raise ValueError(f"Путь не найден: {path}")
    return sorted(
        item for item in path.rglob("*.py")
        if not any(part in EXCLUDED for part in item.relative_to(path).parts)
    )


def imports(source):
    found = []
    for node in sorted(
        (node for node in ast.walk(ast.parse(source)) if isinstance(node, (ast.Import, ast.ImportFrom))),
        key=lambda item: (item.lineno, item.col_offset),
    ):
        if isinstance(node, ast.Import):
            found.extend(
                {"line": node.lineno, "module": item.name, "name": item.asname or item.name}
                for item in node.names
            )
        else:
            found.extend(
                {
                    "line": node.lineno,
                    "module": "." * node.level + (node.module or ""),
                    "name": item.asname or item.name,
                }
                for item in node.names
            )
    return found


def symbols(source):
    found = []
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found.append(function(node))
        elif isinstance(node, ast.ClassDef):
            found.append(classname(node))
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            found.extend(globals(node))
    return found


def function(node):
    arguments = node.args.posonlyargs + node.args.args + node.args.kwonlyargs
    return {
        "line": node.lineno,
        "name": node.name,
        "kind": "function",
        "inputs": ", ".join(ast.unparse(item.annotation) if item.annotation else "?" for item in arguments),
        "output": ast.unparse(node.returns) if node.returns else "?",
    }


def classname(node):
    return {
        "line": node.lineno,
        "name": node.name,
        "kind": "class",
        "inputs": ", ".join(ast.unparse(item) for item in node.bases) or "-",
        "output": "-",
    }


def globals(node):
    names = node.targets if isinstance(node, ast.Assign) else [node.target]
    return [
        {
            "line": node.lineno,
            "name": target.id,
            "kind": "global",
            "inputs": "-",
            "output": ast.unparse(node.annotation) if isinstance(node, ast.AnnAssign) else "?",
        }
        for target in names if isinstance(target, ast.Name)
    ]
