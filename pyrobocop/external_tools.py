"""Запуск статических проверок клонов и комментариев."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from pyrobocop.policy import LINE_LENGTH

KINDS = {"exact": "exact", "renamed": "renamed", "gap": "gap", "ast": "ast"}


def binary(command):
    if len(command) == 1 and Path(command[0]).name == command[0]:
        path = Path(sys.executable).with_name(command[0])
        if path.is_file():
            return (str(path),)
    return command


def shares(data, sources):
    paths = {path.resolve(): path for path in sources}
    found = {
        path: {kind: set() for kind in KINDS.values()} for path in sources
    }
    try:
        for item in data["duplicates"]:
            kind = item["kind"]
            if kind == "similar":
                kind = item.get("method", "")
            if kind not in KINDS:
                continue
            for side in ("firstFile", "secondFile"):
                entry = item[side]
                path = paths.get(Path(entry["name"]).resolve())
                if path is not None:
                    found[path][KINDS[kind]].update(
                        range(entry["start"], entry["end"] + 1)
                    )
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Неверный формат отчёта jscpd: {error}") from error
    return {
        path: {
            kind: round(len(lines) * 100 / len(source.splitlines()), 2)
            if source.splitlines()
            else "нет данных"
            for kind, lines in found[path].items()
        }
        for path, source in sources.items()
    }


def comments(paths, command=("ruff",)):
    try:
        result = subprocess.run(
            [
                *binary(command),
                "check",
                "--isolated",
                "--no-cache",
                "--ignore-noqa",
                "--select",
                "ERA001",
                "--output-format",
                "json",
                *(str(path) for path in paths),
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except FileNotFoundError as error:
        raise ValueError(f"Ruff недоступен: {command[0]}") from error
    except subprocess.TimeoutExpired as error:
        raise ValueError("Ruff превысил время ожидания") from error
    if result.returncode not in (0, 1):
        raise ValueError(
            f"Ruff не проверил исходники: {result.stderr.strip()}"
        )
    try:
        items = json.loads(result.stdout)
        names = {path.resolve(): path for path in paths}
        counts = {path: 0 for path in paths}
        for item in items:
            path = names.get(Path(item["filename"]).resolve())
            if path is not None and item["code"] == "ERA001":
                counts[path] += 1
        return counts
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Неверный формат отчёта Ruff: {error}") from error


def style(paths, command=("ruff",)):
    if not paths:
        return {}
    names = {path.resolve(): path for path in paths}
    found = {path: {"formatted": True, "violations": []} for path in paths}
    for action, arguments in (
        ("форматирование", ("format", "--check")),
        ("правила PEP 8", ("check", "--select", "E,W", "--preview", "--ignore-noqa")),
    ):
        try:
            result = subprocess.run(
                [
                    *binary(command),
                    *arguments,
                    "--isolated",
                    "--no-cache",
                    "--line-length",
                    str(LINE_LENGTH),
                    "--output-format",
                    "json",
                    *(str(path) for path in paths),
                ],
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
        except FileNotFoundError as error:
            raise ValueError(f"Ruff недоступен: {command[0]}") from error
        except subprocess.TimeoutExpired as error:
            raise ValueError(
                f"Ruff превысил время ожидания: {action}"
            ) from error
        if result.returncode not in (0, 1):
            raise ValueError(
                f"Ruff не проверил {action}: {result.stderr.strip()}"
            )
        try:
            items = json.loads(result.stdout)
            for item in items:
                path = names.get(Path(item["filename"]).resolve())
                if path is not None:
                    if action == "форматирование":
                        found[path]["formatted"] = False
                    else:
                        found[path]["violations"].append(
                            {
                                "code": item["code"],
                                "message": item["message"],
                                "location": {
                                    "row": item["location"]["row"],
                                    "column": item["location"]["column"],
                                },
                            }
                        )
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(
                f"Неверный формат отчёта Ruff: {error}"
            ) from error
    return found


def pylint(paths, command=("pylint",)):
    if not paths:
        return {}
    try:
        result = subprocess.run(
            [
                *binary(command),
                "--output-format=json",
                "--reports=n",
                "--score=n",
                "--persistent=n",
                *(str(path) for path in paths),
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except FileNotFoundError as error:
        raise ValueError(f"Pylint недоступен: {command[0]}") from error
    except subprocess.TimeoutExpired as error:
        raise ValueError("Pylint превысил время ожидания") from error
    if (
        result.returncode & 32
        or result.returncode > 31
        or result.returncode < 0
    ):
        raise ValueError(
            f"Pylint не проверил исходники: {result.stderr.strip()}"
        )
    try:
        names = {path.resolve(): path for path in paths}
        found = {path: [] for path in paths}
        for item in json.loads(result.stdout):
            path = names.get(
                Path(
                    item["abspath"] if "abspath" in item else item["path"]
                ).resolve()
            )
            if path is not None:
                found[path].append(
                    {
                        "line": item["line"],
                        "column": item["column"],
                        "message-id": item["message-id"],
                        "message": item["message"],
                    }
                )
        return found
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Неверный формат отчёта Pylint: {error}") from error


def clones(sources, command=("jscpd",)):
    if not sources:
        return {}
    with tempfile.TemporaryDirectory() as folder:
        try:
            result = subprocess.run(
                [
                    *binary(command),
                    "--no-gitignore",
                    "--format",
                    "python",
                    "--ignore-identifiers",
                    "--ignore-literals",
                    "--skip-comments",
                    "--min-tokens",
                    "20",
                    "--min-lines",
                    "5",
                    "--max-gap-lines",
                    "2",
                    "--similarity=0.8",
                    "--reporters",
                    "json",
                    "--output",
                    folder,
                    "--absolute",
                    *(str(path.resolve()) for path in sources),
                ],
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
                cwd=folder,
            )
        except FileNotFoundError as error:
            raise ValueError(f"jscpd недоступен: {command[0]}") from error
        except subprocess.TimeoutExpired as error:
            raise ValueError("jscpd превысил время ожидания") from error
        if result.returncode not in (0, 1):
            raise ValueError(
                f"jscpd не проверил исходники: {result.stderr.strip()}"
            )
        try:
            data = json.loads(
                (Path(folder) / "jscpd-report.json").read_text(
                    encoding="utf-8"
                )
            )
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise ValueError(
                f"Не удалось прочитать отчёт jscpd: {error}"
            ) from error
        return shares(data, sources)
