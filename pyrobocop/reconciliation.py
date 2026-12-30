"""Консервативная сводка диагностик: группировка по известной семантике и позиции."""

import ast
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, replace
from functools import lru_cache
import re
import tokenize

from pyrobocop import diagnostics, policy, sarif_export

# Только подтверждённые семейства. Одинаковый ID произвольных инструментов
# не является доказательством эквивалентности.
LINE_RULES = {
    ("ruff", "E501"): "quality.line_length",
    ("flake8", "E501"): "quality.line_length",
    ("pylint", "C0301"): "quality.line_length",
    ("pyrobocop", "style.E501"): "quality.line_length",
    ("ruff", "C901"): "quality.cyclomatic",
    ("flake8", "C901"): "quality.cyclomatic",
    ("flake8", "R701"): "quality.cyclomatic",
    ("pyrobocop", "metric.cyclomatic"): "quality.cyclomatic",
    ("ruff", "D100"): "quality.module_docstring",
    ("pylint", "C0114"): "quality.module_docstring",
    ("ruff", "D101"): "quality.class_docstring",
    ("pylint", "C0115"): "quality.class_docstring",
    ("ruff", "D102"): "quality.function_docstring",
    ("ruff", "D103"): "quality.function_docstring",
    ("ruff", "D105"): "quality.function_docstring",
    ("ruff", "D107"): "quality.function_docstring",
    ("pylint", "C0116"): "quality.function_docstring",
    ("ruff", "PLW0120"): "quality.loop_else",
    ("pylint", "W0120"): "quality.loop_else",
    ("ruff", "PLR0913"): "quality.too_many_arguments",
    ("pylint", "R0913"): "quality.too_many_arguments",
    ("ruff", "PLR0914"): "quality.too_many_locals",
    ("pylint", "R0914"): "quality.too_many_locals",
    ("ruff", "PLR0915"): "quality.too_many_statements",
    ("pylint", "R0915"): "quality.too_many_statements",
}
BANDIT_EQUIVALENTS = {
    "101",
    "102",
    "105",
    "106",
    "107",
    "108",
    "301",
    "307",
    "501",
    "506",
    "602",
    "603",
}
TYPE_EQUIVALENTS = {
    "reportArgumentType",
    "reportAssignmentType",
    "reportReturnType",
    "reportMissingImports",
    "reportUndefinedVariable",
    "reportUnusedImport",
    "reportOptionalMemberAccess",
    "reportOptionalSubscript",
    "reportOptionalCall",
}
LEVEL_RANK = {"none": 0, "note": 1, "warning": 2, "error": 3}


@dataclass(frozen=True)
class Evidence:
    tool: str
    status: str
    index: int
    finding: diagnostics.Finding
    column: int
    column_kind: str
    contextual_exclusion: dict | None = None

    @property
    def exclusion(self):
        return (
            policy.exclusion(self.tool, self.finding.rule)
            or self.contextual_exclusion
        )

    def document(self):
        return {
            "tool": self.tool,
            "status": self.status,
            "index": self.index,
            **asdict(self.finding),
            "comparisonColumn": self.column,
            "comparisonColumnKind": self.column_kind if self.column else None,
        }

    @property
    def level(self):
        if self.finding.kind != "fail":
            return "none"
        level = sarif_export.LEVELS.get(
            self.finding.severity.casefold(), "warning"
        )
        return level if level != "none" else "warning"


def in_node(node, point):
    return (
        (node.lineno, node.col_offset)
        <= point
        < (node.end_lineno, node.end_col_offset)
    )


def complex_slice(node, point):
    parts = [
        part
        for part in (node.lower, node.upper, node.step)
        if part is not None
    ]
    return (
        in_node(node, point)
        and any(
            isinstance(part, (ast.BinOp, ast.Call, ast.Subscript))
            for part in parts
        )
        and not any(in_node(part, point) for part in parts)
    )


@lru_cache(maxsize=32)
def source_context(root, filename):
    try:
        path = (root / filename).resolve()
        if not path.is_relative_to(root.resolve()):
            return [], []
        with tokenize.open(path) as stream:
            source = stream.read()
        nodes = [
            node
            for node in ast.walk(ast.parse(source))
            if isinstance(
                node,
                (
                    ast.Slice,
                    ast.ClassDef,
                    ast.FunctionDef,
                    ast.AsyncFunctionDef,
                ),
            )
        ]
        return source.splitlines(), nodes
    except (
        OSError,
        ValueError,
        SyntaxError,
        UnicodeError,
        LookupError,
        RuntimeError,
        tokenize.TokenError,
    ):
        return [], []


def contextual_exclusion(report, finding, column):
    if (
        report.tool != "flake8"
        or finding.rule not in {"E203", "E701", "E704"}
        or report.root is None
    ):
        return None
    lines, nodes = source_context(report.root, finding.file)
    if finding.rule == "E203" and column and 0 < finding.line <= len(lines):
        source = lines[finding.line - 1]
        tail = source[column - 1 :]
        stripped = tail.lstrip(" \t")
        if stripped.startswith(":"):
            colon = column - 1 + len(tail) - len(stripped)
            point = (finding.line, len(source[:colon].encode("utf-8")))
            if any(
                complex_slice(node, point)
                for node in nodes
                if isinstance(node, ast.Slice)
            ):
                return policy.contextual_decision("slice_spacing")
    elif finding.rule in {"E701", "E704"}:
        for node in nodes:
            if (
                isinstance(node, ast.Slice)
                or node.lineno != finding.line
                or len(node.body) != 1
            ):
                continue
            body = node.body[0]
            if (
                body.lineno == node.lineno
                and isinstance(body, ast.Expr)
                and isinstance(body.value, ast.Constant)
                and body.value.value is Ellipsis
            ):
                return policy.contextual_decision("ellipsis_stub")
    return None


def evidence(reports):
    source_context.cache_clear()
    for report in reports:
        known_kind = sarif_export.known_column_kind(report)
        column = sarif_export.column_reader(report, known_kind)
        for index, item in enumerate(report.findings):
            # Не сравниваем колонки неизвестных единиц на Unicode-строках.
            position = (
                column(item) if known_kind or report.root is not None else 0
            )
            yield Evidence(
                report.tool,
                report.status,
                index,
                item,
                position,
                known_kind or "unicodeCodePoints",
                contextual_exclusion(report, item, position),
            )


def shared_rule(tool, rule):
    if (tool, rule) in LINE_RULES:
        return LINE_RULES[tool, rule], True
    code = rule.removeprefix("style.") if tool == "pyrobocop" else rule
    if (
        tool in {"ruff", "flake8", "pyrobocop"}
        and (tool != "pyrobocop" or rule.startswith("style."))
        and re.fullmatch(r"[EFW]\d{3}", code)
    ):
        return "quality.lint." + code, False
    if tool in {"ruff", "bandit"} and rule[:1] == (
        "S" if tool == "ruff" else "B"
    ):
        if rule[1:] in BANDIT_EQUIVALENTS:
            return "quality.security.B" + rule[1:], False
    if tool == "pylint" and rule in {"W0611", "W0612"}:
        return "quality.lint." + {"W0611": "F401", "W0612": "F841"}[
            rule
        ], False
    if tool in {"pyright", "basedpyright"} and rule in TYPE_EQUIVALENTS:
        return "quality.typing." + rule, False
    return None


def group_key(item):
    value = item.finding
    shared = shared_rule(item.tool, value.rule)
    if (
        value.kind != "fail"
        or item.exclusion
        or not shared
        or not value.file
        or value.line <= 0
    ):
        return None
    rule, line_only = shared
    if line_only:
        return rule, value.file, value.line
    if not item.column:
        return None
    # Для разных типизаторов сохраняем независимость при разных объяснениях.
    message = value.message if item.tool in {"pyright", "basedpyright"} else ""
    return rule, value.file, value.line, item.column_kind, item.column, message


def groups(items):
    candidates = defaultdict(list)
    standalone = []
    for item in items:
        key = group_key(item)
        if key is None:
            standalone.append((f"{item.tool}:{item.finding.rule}", [item]))
        else:
            candidates[key].append(item)
    for key, members in candidates.items():
        multiplicity = Counter(
            (item.tool, item.finding.rule) for item in members
        )
        if max(multiplicity.values()) > 1:
            # Несколько находок одного правила в той же позиции неоднозначны.
            standalone.extend((key[0], [item]) for item in members)
        else:
            standalone.append((key[0], members))
    return standalone


def measurement(item, rule, limits):
    finding = item.finding
    props = finding.properties
    if "value" in props and "threshold" in props:
        return {"value": props["value"], "threshold": props["threshold"]}
    if rule == "quality.line_length":
        match = re.search(r"(\d+)\s*(?:>|/|out of)\s*(\d+)", finding.message)
        return (
            {"value": int(match[1]), "threshold": int(match[2])}
            if match
            else None
        )
    if rule == "quality.cyclomatic":
        match = re.search(r"\((\d+)(?:\s*>\s*(\d+))?\)", finding.message)
        if match:
            return {
                "value": int(match[1]),
                "threshold": int(match[2])
                if match[2]
                else limits["max_cyclomatic"],
            }
    return None


def contested(item, failures):
    finding = item.finding
    if item.tool != "pythonic_extractor" or not finding.is_perfume:
        return [], ""
    if finding.rule == "pythonic.PE009":
        start = finding.properties.get("else_start")
        end = finding.properties.get("else_end")
        matches = [
            v
            for v in failures
            if v.finding.file == finding.file
            and (v.tool, v.finding.rule)
            in {("ruff", "PLW0120"), ("pylint", "W0120")}
            and (
                v.finding.line == finding.line
                or (
                    start is not None
                    and end is not None
                    and start <= v.finding.line <= end
                )
            )
        ]
        if finding.properties.get("loop_has_break") is False or matches:
            return (
                matches,
                "For-else без подтверждённого break не считается Code Perfume.",
            )
    if finding.rule in {"pythonic.PE003", "pythonic.PE004", "pythonic.PE005"}:
        matches = [
            v
            for v in failures
            if v.tool == "ruff"
            and v.finding.rule == "C416"
            and v.finding.file == finding.file
            and v.finding.line == finding.line
            and v.column > 0
            and v.column == item.column
            and v.column_kind == item.column_kind
        ]
        if matches:
            return (
                matches,
                "Ruff C416 отмечает избыточную comprehension в этой позиции.",
            )
    return [], ""


def representative(rule, members, limits, failures):
    measures = [(item, measurement(item, rule, limits)) for item in members]
    # Более строгий максимальный порог имеет приоритет; серьёзность берём
    # максимальную по всей группе независимо от выбранного сообщения.
    best, _ = min(
        measures,
        key=lambda entry: (
            entry[1]["threshold"]
            if rule in {"quality.line_length", "quality.cyclomatic"}
            and entry[1]
            else float("inf"),
            -LEVEL_RANK[entry[0].level],
            entry[0].tool,
            entry[0].index,
        ),
    )
    base = best.finding
    properties = {
        **base.properties,
        "evidence": [item.document() for item in members],
        "sources": sorted({item.tool for item in members}),
    }
    if any(value for _, value in measures):
        properties["measurements"] = [
            {"tool": item.tool, "rule": item.finding.rule, **value}
            for item, value in measures
            if value is not None
        ]
        if rule == "quality.cyclomatic":
            properties["measurementDisagreement"] = (
                len(
                    {
                        value["value"]
                        for _, value in measures
                        if value is not None
                    }
                )
                > 1
            )
    matches, reason = contested(best, failures)
    if reason:
        properties.update(
            {
                "category": "contested_perfume",
                "conflictReason": reason,
                "conflictingEvidence": [item.document() for item in matches],
            }
        )
    level = max((item.level for item in members), key=LEVEL_RANK.get)
    if base.kind == "fail" and (decision := best.exclusion):
        # Защита при импорте старого/нестандартного отчёта, даже если
        # правило было исполнено вопреки эффективному профилю.
        properties.update(
            {
                "category": "policy_excluded",
                "conflictReason": decision["reason"],
                "policyDecision": decision["id"],
            }
        )
        return replace(
            base,
            rule=rule,
            severity="none",
            kind="informational",
            column=0,
            properties=properties,
        )
    # Unified SARIF использует Unicode code points; UTF-16 остаётся в evidence.
    column = best.column if best.column_kind == "unicodeCodePoints" else 0
    return replace(
        base, rule=rule, severity=level, column=column, properties=properties
    )


@dataclass
class Resolution:
    report: diagnostics.Report
    policy: dict
    statuses: list[dict]
    raw_warnings: int
    raw_perfumes: int

    def summary(self):
        summary = self.report.summary()
        contested_count = sum(
            f.properties.get("category") == "contested_perfume"
            for f in self.report.findings
        )
        excluded_count = sum(
            f.properties.get("category") == "policy_excluded"
            for f in self.report.findings
        )
        return {
            "raw_warning_count": self.raw_warnings,
            "warning_count": summary["warning_count"],
            "duplicate_warning_count": self.raw_warnings
            - summary["warning_count"]
            - excluded_count,
            "excluded_warning_count": excluded_count,
            "raw_perfume_count": self.raw_perfumes,
            "perfume_count": summary["perfume_count"],
            "contested_perfume_count": contested_count,
            "observation_count": summary["observation_count"]
            - contested_count
            - excluded_count,
            "measurement_disagreement_count": sum(
                f.properties.get("measurementDisagreement", False)
                for f in self.report.findings
            ),
            "incomplete_count": sum(
                s["status"] in {"error", "not_configured", "unavailable"}
                for s in self.statuses
            ),
        }

    def document(self):
        return {
            "version": 1,
            "policy": self.policy,
            "status": self.report.status,
            "summary": self.summary(),
            "tools": self.statuses,
            "findings": self.report.document()["findings"],
        }


def resolve(reports, options=None):
    """Положительные и неизвестные результаты не сливаются с нарушениями."""
    selected = list(reports)
    settings = policy.document(options)
    items = list(evidence(selected))
    violations = [item for item in items if item.finding.kind == "fail"]
    conflicts_by_file = defaultdict(list)
    for item in violations:
        if (item.tool, item.finding.rule) in {
            ("ruff", "PLW0120"),
            ("pylint", "W0120"),
            ("ruff", "C416"),
        }:
            conflicts_by_file[item.finding.file].append(item)
    findings = [
        representative(
            rule,
            members,
            settings["thresholds"],
            conflicts_by_file.get(members[0].finding.file, []),
        )
        for rule, members in groups(items)
    ]
    findings.sort(key=lambda f: (f.file, f.line, f.column, f.rule, f.message))
    statuses = [
        {"tool": report.tool, "status": report.status, "detail": report.detail}
        for report in selected
    ]
    incomplete = [
        s
        for s in statuses
        if s["status"] in {"error", "not_configured", "unavailable"}
    ]
    status = (
        "error"
        if incomplete
        else "ok"
        if any(s["status"] == "ok" for s in statuses)
        else "not_applicable"
    )
    report = diagnostics.Report(
        "pyrobocop_unified",
        status,
        policy.NAME,
        findings,
        "; ".join(f"{s['tool']}: {s['detail'] or s['status']}" for s in incomplete),
    )
    return Resolution(
        report,
        settings,
        statuses,
        len(violations),
        sum(item.finding.is_perfume for item in items),
    )
