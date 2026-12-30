"""Чтение результатов внешних анализаторов без запуска исходного кода."""

import json
from pathlib import Path


def same(name, path, root, report):
    entry = Path(name)
    if entry.is_absolute():
        return entry.resolve() == path.resolve()
    return any(
        (base / entry).resolve() == path.resolve()
        for base in (root, report.parent, Path.cwd())
    )


def percent(part, whole):
    return round(part * 100 / whole, 2) if whole else "нет данных"


def coverage_data(report):
    try:
        data = json.loads(report.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return "нет данных"
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(
            f"Не удалось прочитать отчёт покрытия {report}: {error}"
        ) from error
    try:
        return dict(data["files"].items())
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError(
            f"Неверный формат отчёта покрытия {report}: {error}"
        ) from error


def coverage(report, path, root):
    data = coverage_data(report)
    if data == "нет данных":
        return data
    try:
        entries = [
            item["summary"]
            for name, item in data.items()
            if same(name, path, root, report)
        ]
        if not entries:
            return "нет данных"
        entry = entries[0]
        return {
            "lines": percent(entry["covered_lines"], entry["num_statements"]),
            "branches": (
                percent(entry["covered_branches"], entry["num_branches"])
                if "num_branches" in entry
                else "нет данных"
            ),
        }
    except (KeyError, TypeError, ZeroDivisionError) as error:
        raise ValueError(
            f"Неверный формат отчёта покрытия {report}: {error}"
        ) from error


def coverage_total(report, paths, root):
    data = coverage_data(report)
    if data == "нет данных" or not paths:
        return "нет данных"
    try:
        entries = [
            next(
                item["summary"]
                for name, item in data.items()
                if same(name, path, root, report)
            )
            for path in paths
        ]
        covered = sum(entry["covered_lines"] for entry in entries)
        total = sum(entry["num_statements"] for entry in entries)
        return {
            "lines": (
                min(percent(covered, total), 99.99)
                if total and covered < total
                else percent(covered, total)
            ),
            "branches": (
                percent(
                    sum(entry["covered_branches"] for entry in entries),
                    sum(entry["num_branches"] for entry in entries),
                )
                if all("num_branches" in entry for entry in entries)
                else "нет данных"
            ),
            "covered_lines": covered,
            "num_statements": total,
        }
    except StopIteration:
        return "нет данных"
    except (KeyError, TypeError, ZeroDivisionError) as error:
        raise ValueError(
            f"Неверный формат отчёта покрытия {report}: {error}"
        ) from error


def types(report, path, root):
    try:
        lines = report.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return "нет данных"
    except (OSError, UnicodeError) as error:
        raise ValueError(
            f"Не удалось прочитать отчёт mypy {report}: {error}"
        ) from error
    try:
        return sum(
            same(item["file"], path, root, report)
            and item["severity"] == "error"
            for item in (json.loads(line) for line in lines if line.strip())
        )
    except (KeyError, TypeError, json.JSONDecodeError) as error:
        raise ValueError(
            f"Неверный формат отчёта mypy {report}: {error}"
        ) from error


def mutations(report):
    try:
        data = json.loads(report.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return "нет данных"
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(
            f"Не удалось прочитать отчёт mutmut {report}: {error}"
        ) from error
    try:
        counts = {
            key: data[key]
            for key in ("killed", "survived", "no_tests", "total")
        }
        if any(
            isinstance(value, bool) or not isinstance(value, int) or value < 0
            for value in counts.values()
        ):
            raise ValueError("счётчики должны быть неотрицательными целыми")
        counts["coverage"] = percent(
            counts["killed"],
            counts["killed"] + counts["survived"] + counts["no_tests"],
        )
        return counts
    except (KeyError, TypeError) as error:
        raise ValueError(
            f"Неверный формат отчёта mutmut {report}: {error}"
        ) from error
