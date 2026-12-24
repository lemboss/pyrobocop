"""Сводка изменений файла по локальной истории Git."""

import subprocess
from collections import Counter
from pathlib import Path


def command(args):
    try:
        return subprocess.run(
            args, capture_output=True, text=True, timeout=10, check=False
        )
    except FileNotFoundError:
        return "нет данных"
    except subprocess.TimeoutExpired as error:
        raise ValueError(
            f"Git превысил время ожидания для {args[-1]}"
        ) from error


def volatility(path):
    result = command(
        ["git", "-C", str(path.parent), "rev-parse", "--show-toplevel"]
    )
    if result == "нет данных" or result.returncode:
        return "нет данных"
    root = Path(result.stdout.strip()).resolve()
    result = command(
        [
            "git",
            "-C",
            root,
            "log",
            "--follow",
            "--format=commit:%aI",
            "--numstat",
            "--",
            str(path.resolve().relative_to(root)),
        ]
    )
    if result.returncode:
        raise ValueError(
            f"Git не прочитал историю {path}: {result.stderr.strip()}"
        )
    dates = []
    changed = 0
    for line in result.stdout.splitlines():
        if line.startswith("commit:"):
            dates.append(line[7:17])
        elif "\t" in line:
            added, deleted, _ = line.split("\t", 2)
            if added.isdecimal() and deleted.isdecimal():
                changed += int(added) + int(deleted)
    if not dates:
        return "нет данных"
    return {
        "commits": len(dates),
        "changed_lines": changed,
        "first": min(dates),
        "last": max(dates),
        "months": dict(sorted(Counter(date[:7] for date in dates).items())),
    }
