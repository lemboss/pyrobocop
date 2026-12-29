"""Максимально строгий совместимый профиль и явные решения о конфликтах."""

from pyrobocop import config

NAME = "strict-compatible"
LINE_LENGTH = 79
DECISIONS = (
    {
        "id": "class_docstring_spacing",
        "tool": "ruff",
        "keep": ["D211"],
        "exclude": ["D203"],
        "reason": "Без пустой строки перед docstring класса; совместимо с Ruff format.",
    },
    {
        "id": "docstring_summary",
        "tool": "ruff",
        "keep": ["D212"],
        "exclude": ["D213"],
        "reason": "Summary начинается на первой строке docstring (PEP 257).",
    },
    {
        "id": "magic_trailing_comma",
        "tool": "ruff",
        "keep": ["COM812", "style.format"],
        "exclude": ["COM819"],
        "reason": "Не запрещаем trailing comma, сохраняющую многострочное форматирование.",
    },
    {
        "id": "binary_operator_break",
        "tool": "flake8",
        "keep": ["W504"],
        "exclude": ["W503"],
        "reason": "Перенос перед бинарным оператором согласован с PEP 8 и форматтером.",
    },
    {
        "id": "slice_spacing",
        "tool": "flake8",
        "keep": ["style.format", "ruff:E203"],
        "exclude": [],
        "conditional_exclude": ["E203"],
        "reason": "Пробел у разделителя сложного среза допустим; вне среза E203 остаётся активным.",
    },
    {
        "id": "ellipsis_stub",
        "tool": "flake8",
        "keep": ["style.format"],
        "exclude": [],
        "conditional_exclude": ["E701", "E704"],
        "reason": "Однострочное объявление с единственным Ellipsis допускается форматтером; прочие E701/E704 остаются.",
    },
    {
        "id": "intentional_none",
        "tool": "pyrobocop",
        "keep": ["metric.none_count"],
        "exclude": [],
        "reason": "Аннотация и намеренный void-возврат не являются неожиданным None.",
    },
    {
        "id": "perfume_vs_violation",
        "tool": "pythonic_extractor",
        "keep": ["ruff:PLW0120", "pylint:W0120"],
        "exclude": [],
        "reason": "For-else без break остаётся наблюдением, а не положительной находкой.",
    },
)


def excluded_rules(tool):
    return tuple(
        rule
        for item in DECISIONS
        if item["tool"] == tool
        for rule in item["exclude"]
    )


RUFF_IGNORE = excluded_rules("ruff")
FLAKE8_IGNORE = excluded_rules("flake8")


def exclusion(tool, rule):
    return next(
        (
            decision
            for decision in DECISIONS
            if decision["tool"] == tool and rule in decision["exclude"]
        ),
        None,
    )


def contextual_decision(identifier):
    return next(
        decision for decision in DECISIONS if decision["id"] == identifier
    )


def limit(options, key):
    value = getattr(options, key, None)
    return config.DEFAULTS[key] if value is None else value


def thresholds(options=None):
    return {
        "max_line_length": LINE_LENGTH,
        "max_cyclomatic": limit(options, "max_cyclomatic"),
        "max_annotation_depth": limit(options, "max_annotation_depth"),
    }


def document(options=None):
    return {
        "name": NAME,
        "thresholds": thresholds(options),
        "decisions": list(DECISIONS),
    }
