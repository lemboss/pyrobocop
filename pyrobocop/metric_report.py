"""Структурированные значения метрик и диагностика превышения порогов."""

from dataclasses import dataclass, field

from pyrobocop.diagnostics import Finding


@dataclass
class MetricResult:
    lines: list[str]
    value: object
    findings: list[Finding] = field(default_factory=list)


def threshold(key, value, limit, *, lower=False, name="", line=0):
    exceeded = value < limit if lower else value > limit
    if not exceeded:
        return []
    label = f"{key} {name}" if name else key
    comparison = "ниже минимума" if lower else "выше максимума"
    properties = {
        "value": value,
        "threshold": limit,
        "limitKind": "min" if lower else "max",
    }
    if name:
        properties["symbol"] = name
    return [
        Finding(
            f"metric.{key}",
            "warning",
            f"{label}: {value:g} {comparison} {limit:g}",
            line=line,
            properties=properties,
        )
    ]


def available(value):
    """В машинном отчёте отсутствие числовых данных — null, не ноль."""
    return None if value == "нет данных" else value


def optional_values(value):
    if value == "нет данных":
        return None
    return {key: available(number) for key, number in value.items()}
