"""Экспорт нормализованных диагностик в OASIS SARIF 2.1.0."""

import tokenize
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

VERSION = "2.1.0"
SCHEMA = "https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/schemas/sarif-schema-2.1.0.json"
LEVELS = {
    "error": "error",
    "fatal": "error",
    "critical": "error",
    "high": "error",
    "warning": "warning",
    "medium": "warning",
    "warn": "warning",
    "note": "note",
    "info": "note",
    "information": "note",
    "low": "note",
    "convention": "note",
    "refactor": "note",
    "none": "none",
}
COLUMN_KINDS = {
    "pyright": "utf16CodeUnits",
    "basedpyright": "utf16CodeUnits",
    "ruff": "unicodeCodePoints",
    "pyrobocop": "unicodeCodePoints",
    "pythonic_extractor": "unicodeCodePoints",
}


def known_column_kind(report):
    if report.tool == "codeql" and isinstance(report.native, dict):
        kinds = {
            run.get("columnKind") for run in report.native.get("runs", [])
        }
        if len(kinds) == 1 and kinds <= {
            "utf16CodeUnits",
            "unicodeCodePoints",
        }:
            return kinds.pop()
    return COLUMN_KINDS.get(report.tool)


def column_reader(report, kind):
    @lru_cache(maxsize=32)
    def lines(filename):
        try:
            root = report.root.resolve()
            path = (root / filename).resolve()
            if path.is_relative_to(root):
                with tokenize.open(path) as stream:
                    return stream.read().split("\n")
        except (OSError, UnicodeError, SyntaxError, LookupError, RuntimeError):
            pass
        return []

    def column(finding):
        if finding.column <= 0 or finding.line <= 0:
            return 0
        if kind or report.root is None:
            return finding.column
        source = lines(finding.file)
        if finding.line > len(source):
            return 0
        prefix = source[finding.line - 1][: finding.column - 1]
        # У неизвестных форматов байты, UTF-16 и code points совпадают на ASCII.
        if len(prefix) == finding.column - 1 and prefix.isascii():
            return finding.column
        return 0

    return column


def location(finding, column):
    """Не придумываем файл, строку или столбец, если их нет."""
    path = Path(finding.file)
    uri = (
        path.as_uri()
        if path.is_absolute()
        else quote(path.as_posix(), safe="/")
    )
    physical = {"artifactLocation": {"uri": uri}}
    if finding.line > 0:
        region = {"startLine": finding.line}
        if column > 0:
            region["startColumn"] = column
        physical["region"] = region
    return {"physicalLocation": physical}


def result(finding, indexes, column):
    rule = finding.rule or "unknown"
    item = {
        "ruleId": rule,
        "ruleIndex": indexes[rule],
        "level": LEVELS.get(finding.severity.casefold(), "warning"),
        "message": {"text": finding.message},
        "properties": {
            **finding.properties,
            "originalSeverity": finding.severity,
        },
    }
    if finding.kind != "fail":
        item["kind"] = finding.kind
        item["level"] = "none"
    elif item["level"] == "none":
        item["kind"] = "informational"
    if finding.file:
        item["locations"] = [location(finding, column)]
        if finding.column > 0 and not column:
            item["properties"]["originalColumn"] = finding.column
    return item


def invocation(report):
    successful = report.status == "ok"
    item = {"executionSuccessful": successful}
    if not successful:
        item["toolExecutionNotifications"] = [
            {
                "level": "error",
                "message": {"text": report.detail or report.status},
            }
        ]
    return item


def run(report):
    rules = sorted({item.rule or "unknown" for item in report.findings})
    indexes = {rule: index for index, rule in enumerate(rules)}
    kind = known_column_kind(report)
    column = column_reader(report, kind)
    entry = {
        "tool": {
            "driver": {
                "name": report.tool,
                "rules": [{"id": rule} for rule in rules],
            }
        },
        "columnKind": kind or "unicodeCodePoints",
        "results": [
            result(item, indexes, column(item)) for item in report.findings
        ],
        "properties": {"status": report.status, "profile": report.profile},
    }
    if report.detail:
        entry["properties"]["detail"] = report.detail
    if report.status != "not_applicable":
        entry["invocations"] = [invocation(report)]
    return entry


def document(reports):
    """Один run на анализатор, включая пустые и незавершённые проверки."""
    return {
        "$schema": SCHEMA,
        "version": VERSION,
        "runs": [run(report) for report in reports],
    }
