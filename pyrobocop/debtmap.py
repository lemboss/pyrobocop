"""Нормализация опубликованного формата Debtmap Unified JSON v4."""

import json
from pathlib import Path

from pyrobocop.diagnostics import Finding, relative

PRIORITIES = {"low", "medium", "high", "critical"}
PATTERN_KEYS = ("complexity_pattern", "pattern_type", "pattern_confidence", "pattern_details")


def debt_type(item):
    value = item.get("debt_type")
    if isinstance(value, dict) and len(value) == 1:
        return next(iter(value))
    if item["type"] == "File" and value is None:
        return item["category"]
    raise ValueError("Debtmap: неверный debt_type")


def findings_for_item(item, source, paths):
    location = item["location"]
    filename = relative(location["file"], source)
    if filename not in paths:
        raise ValueError(f"Debtmap: файл вне набора анализа: {filename}")
    priority = item["priority"]
    if priority not in PRIORITIES or item["type"] not in {"File", "Function"}:
        raise ValueError("Debtmap: неизвестный тип или приоритет находки")
    line = location.get("line", 0)
    if not isinstance(line, int) or line < 0:
        raise ValueError("Debtmap: неверная строка")
    rule = debt_type(item)
    properties = {
        key: item[key] for key in ("finding_id", "score", "category", "debt_type", "metrics")
        if key in item
    }
    if "function" in location:
        properties["symbol"] = location["function"]
    message = f"{rule} (score={item['score']}, {item['category']})"
    if "function" in location:
        message += f": {location['function']}"
    yield Finding(f"debtmap.{rule}", priority, message, filename, line, properties=properties)

    pattern = item.get("pattern_type") or item.get("complexity_pattern")
    if pattern:
        # Это наблюдение о форме кода, не доказательство корректного паттерна GoF.
        evidence = {key: item[key] for key in PATTERN_KEYS if key in item}
        yield Finding(
            "debtmap.pattern", "none", f"Обнаружен паттерн сложности: {pattern}",
            filename, line, properties={"category": "pattern_observation", **evidence},
            kind="informational",
        )


def normalize(data, source: Path, paths):
    """Возвращает найденные элементы и ошибки неполного/неизвестного отчёта."""
    if not isinstance(data, dict) or data.get("format_version") != "4.0":
        return [], ["Debtmap: поддерживается только Unified JSON 4.0"]
    try:
        scope = data["receipt"]["scope"]
        items = data["items"]
        if not isinstance(items, list) or not isinstance(data["summary"], dict):
            raise TypeError("items/summary")
        analyzed = scope["analyzed_files"]
        complete = (scope["status"] == "complete" and analyzed == len(paths)
                    and not scope["failed_files"] and not scope["omitted_by_limit"])
    except (KeyError, TypeError) as error:
        return [], [f"Debtmap: неверная структура отчёта: {error}"]
    errors = [] if complete else [
        f"Debtmap: неполный охват ({analyzed} из {len(paths)} файлов), "
        f"scope={json.dumps(scope, ensure_ascii=False)}"
    ]
    findings = []
    for item in items:
        try:
            findings.extend(findings_for_item(item, source, paths))
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            errors.append(f"Debtmap: неверная находка: {error}")
    return findings, errors
