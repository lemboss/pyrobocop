"""Краткий человекочитаемый обзор согласованных результатов."""

from collections import Counter, defaultdict
from html import escape

from pyrobocop import sarif_export

LEVELS = ("error", "warning", "note")
STATUS_LABELS = {
    "ok": "завершена",
    "unavailable": "инструмент недоступен",
    "not_configured": "не настроена",
    "error": "сбой или частичный результат",
    "not_applicable": "неприменима",
}
RULE_LABELS = {
    "quality.line_length": "Слишком длинные строки",
    "quality.cyclomatic": "Сложные функции (много ветвлений)",
    "quality.module_docstring": "Нет описания модуля",
    "quality.class_docstring": "Нет описания класса",
    "quality.function_docstring": "Нет описания функции или метода",
    "quality.loop_else": "Избыточный else у цикла",
    "quality.too_many_arguments": "Слишком много аргументов",
    "quality.too_many_locals": "Слишком много локальных переменных",
    "quality.too_many_statements": "Слишком много инструкций",
    "pyrobocop:metric.function_lines": "Слишком длинные функции",
    "pyrobocop:metric.class_methods": "Слишком много методов в классе",
    "pyrobocop:metric.cognitive": "Код трудно понять из-за сложности",
    "pyrobocop:metric.maintainability": "Низкий индекс сопровождаемости",
    "pyrobocop:metric.none_count": "Потенциальные источники None",
    "pyrobocop:metric.annotation_depth": "Слишком сложные аннотации типов",
    "pyrobocop:metric.dead_code": "Кандидаты на неиспользуемый код",
    "pyrobocop:style.format": "Нужно автоформатирование",
    "mypy:misc": "Разные диагностики mypy",
    "mypy:no-untyped-call": "Вызовы функций без типизации",
    "mypy:no-untyped-def": "Функции без полных аннотаций",
    "mypy:var-annotated": "Переменные без обязательных аннотаций",
    "mypy:import-untyped": "Импорты без информации о типах",
    "ruff:ANN001": "Нет аннотации параметра функции",
    "ruff:ANN201": "Нет типа возвращаемого значения публичной функции",
    "ruff:ANN202": "Нет типа возвращаемого значения приватной функции",
    "ruff:COM812": "Нет завершающей запятой",
    "ruff:I001": "Импорты не отсортированы",
    "ruff:TRY003": "Длинные сообщения при создании исключений",
    "ruff:CPY001": "Нет уведомления об авторских правах",
}


def level(item):
    """Те же уровни, что в согласованной диагностике, без оценки риска."""
    value = sarif_export.LEVELS.get(item.severity.casefold(), "warning")
    return "warning" if value == "none" else value


def breakdown(entries):
    return Counter(level(item) for _, item in entries)


def group_rows(entries, attribute):
    grouped = defaultdict(list)
    for index, item in entries:
        grouped[getattr(item, attribute)].append((index, item))
    return grouped


def card(label, value, css=""):
    return (
        f'<div class="review-card {css}"><span>{escape(label)}</span>'
        f"<strong>{escape(str(value))}</strong></div>"
    )


def table(headers, rows, css=""):
    cells = "".join(f'<th scope="col">{escape(name)}</th>' for name in headers)
    return (
        f'<div class="table"><table class="{css}"><thead><tr>{cells}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def first_priority(entries):
    return min(
        entries, key=lambda entry: (LEVELS.index(level(entry[1])), entry[0])
    )


def file_row(filename, entries):
    counts = breakdown(entries)
    index, _ = first_priority(entries)
    label = escape(filename or "Без привязки к файлу")
    return (
        f'<tr><td><a href="#finding-{index}">{label}</a></td>'
        f"<td>{counts['error']}</td><td>{counts['warning']}</td>"
        f"<td>{counts['note']}</td><td>{len(entries)}</td></tr>"
    )


def priority_files(entries):
    groups = group_rows(entries, "file")

    def priority(name):
        counts = breakdown(groups[name])
        return tuple(-counts[key] for key in LEVELS) + (name,)

    files = sorted((name for name in groups if name), key=priority)
    rows = [file_row(name, groups[name]) for name in files[:5]]
    if "" in groups:
        rows.append(file_row("", groups[""]))
    return (
        "<section><h3>Где начать ревью</h3>"
        "<p>До 5 файлов: сначала по числу ошибок, затем предупреждений и прочих "
        "замечаний. Ссылки ведут к наиболее серьёзной записи файла.</p>"
        + table(
            ("Файл", "Error", "Warning", "Note", "Всего"), rows, "review-files"
        )
        + "</section>"
    )


def short_message(message):
    return message if len(message) <= 220 else message[:219] + "…"


def rule_row(rule, entries):
    index, item = first_priority(entries)
    label = RULE_LABELS.get(rule)
    description = f"<strong>{escape(label)}</strong> " if label else ""
    return (
        f'<tr><td>{description}<a href="#finding-{index}"><code>{escape(rule)}</code></a></td>'
        f"<td>{len(entries)}</td><td>{escape(short_message(item.message))}</td></tr>"
    )


def frequent_rules(entries):
    groups = group_rows(entries, "rule")
    rules = sorted(groups, key=lambda rule: (-len(groups[rule]), rule))[:5]
    return (
        "<section><h3>Самые частые причины</h3>"
        "<p>До 5 правил по количеству согласованных замечаний; частота не равна "
        "серьёзности. Для каждого показан пример сообщения.</p>"
        + table(
            ("Правило", "Число", "Пример"),
            [rule_row(rule, groups[rule]) for rule in rules],
            "review-rules",
        )
        + "</section>"
    )


def status_text(status, count):
    if status == "not_applicable":
        return "Нет применимых проверок"
    result = (
        "Найдены замечания"
        if count
        else "В полученных результатах замечаний нет"
    )
    if status != "ok":
        return f"Проверка неполная. {result}"
    return result


def check_status(resolved):
    counts = Counter(item["status"] for item in resolved.statuses)
    noncompleted = [
        f"<li><strong>{escape(item['tool'])}</strong> — "
        f"{escape(STATUS_LABELS.get(item['status'], item['status']))}"
        f"{': ' + escape(item['detail']) if item['detail'] else ''}</li>"
        for item in resolved.statuses
        if item["status"] != "ok"
    ]
    completed = counts["ok"]
    skipped = counts["not_applicable"]
    incomplete = len(resolved.statuses) - completed - skipped
    details = (
        '<ul class="review-checks">' + "".join(noncompleted) + "</ul>"
        if noncompleted
        else ""
    )
    note = (
        "<p>Нужно завершить недоступные, ненастроенные или ошибочные проверки. "
        "Отсутствие результата не означает отсутствие дефектов.</p>"
        if incomplete
        else ""
    )
    return (
        "<section><h3>Полнота анализа</h3>"
        f"<p>Завершено: <strong>{completed} из {len(resolved.statuses)}</strong> "
        f"выбранных отчётов · Неполных: <strong>{incomplete}</strong> "
        f"· Неприменимых: {skipped}.</p>{note}{details}</section>"
    )


def coverage_value(value):
    return "нет данных" if value is None else f"{value:.2f}%"


def metric_cards(metrics):
    if metrics is None:
        return ""
    files = metrics["files"]
    parsed = sum(item["status"] == "ok" for item in files)
    cards = [card("Разобрано исходных файлов", f"{parsed} из {len(files)}")]
    project = metrics["project"]
    if "project_lines" in project:
        lines = project["project_lines"]
        cards.extend([
            card("Всего строк Python", lines["lines"]),
            card("Строк кода", lines["code"]),
            card("Строк комментариев", lines["comment"]),
            card("Пустых строк", lines["blank"]),
        ])
    if "coverage_total" in project:
        coverage = project["coverage_total"] or {}
        threshold = metrics.get("thresholds", {}).get("min_coverage", 100)
        cards.extend(
            [
                card(
                    f"Покрытие строк (порог {threshold}%)",
                    coverage_value(coverage.get("lines")),
                ),
                card(
                    "Покрытие ветвей", coverage_value(coverage.get("branches"))
                ),
            ]
        )
        if "num_statements" in coverage:
            cards.extend([
                card("Исполняемых строк", coverage["num_statements"]),
                card("Покрытых строк", coverage["covered_lines"]),
            ])
    if "mutation_coverage" in project:
        mutation = project["mutation_coverage"] or {}
        cards.append(
            card(
                "Мутационное покрытие",
                coverage_value(mutation.get("coverage")),
            )
        )
    return '<div class="review-cards">' + "".join(cards) + "</div>"


def counters(summary):
    return (
        "<p>Положительные кандидаты (Code Perfumes): "
        f"<strong>{summary['perfume_count']}</strong> · "
        f"Спорные: {summary['contested_perfume_count']} · "
        f"Наблюдения: {summary['observation_count']}. "
        "Они не компенсируют нарушения.</p>"
        "<p class='review-muted'>"
        f"Исходных замечаний: {summary['raw_warning_count']} · "
        f"Объединено повторов: {summary['duplicate_warning_count']} · "
        f"Исключено политикой: {summary['excluded_warning_count']} · "
        f"Расхождений сложности: {summary['measurement_disagreement_count']}.</p>"
    )


def render(resolved, metrics=None):
    findings = [
        (index, item)
        for index, item in enumerate(resolved.report.findings)
        if item.kind == "fail"
    ]
    summary = resolved.summary()
    counts = breakdown(findings)
    affected = len({item.file for _, item in findings if item.file})
    status = resolved.report.status
    banner = (
        "review-ok" if status == "ok" and not findings else "review-attention"
    )
    cards = [
        card("Уникальных замечаний", summary["warning_count"]),
        card("Ошибок (error)", counts["error"], "review-error"),
        card("Предупреждений (warning)", counts["warning"], "review-warning"),
        card("Прочих замечаний (note)", counts["note"]),
        card("Файлов с замечаниями", affected),
    ]
    overview = f'<div class="review-cards">{"".join(cards)}</div>'
    priorities = ""
    if findings:
        priorities = priority_files(findings) + frequent_rules(findings)
    return (
        '<section class="review-summary" aria-labelledby="review-title">'
        '<h2 id="review-title">Сводка для ревью</h2>'
        f'<p class="review-verdict {banner}">{status_text(status, len(findings))}</p>'
        f"{overview}{metric_cards(metrics)}"
        '<p class="review-muted">Уровни присвоены анализаторами. '
        "Error может означать нарушение строгого правила, а не подтверждённую "
        "ошибку программы. Счётчики относятся только к выбранным проверкам.</p>"
        f"{check_status(resolved)}{counters(summary)}{priorities}"
        '<p><a href="#unified-findings">Перейти ко всем согласованным замечаниям и свидетельствам</a></p>'
        "</section>"
    )


STYLES = """
.review-summary{background:#fff;border:1px solid #dfe3e9;border-radius:12px;padding:20px;margin:20px 0}
.review-summary h2{margin:0 0 16px;font-size:23px}
.review-summary h3{margin:24px 0 8px;font-size:18px}
.review-summary p{line-height:1.55}
.review-verdict{font-size:19px;font-weight:650;padding:12px 16px;border-radius:8px;margin:0 0 16px}
.review-ok{background:#e8f5e9;color:#176435}
.review-attention{background:#fff3dc;color:#804b00}
.review-cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:10px 0}
.review-card{display:flex;flex-direction:column;gap:8px;padding:12px;border-radius:8px;background:#edf1f5}
.review-card span{font-size:13px;font-weight:500}
.review-card strong{font-size:26px;line-height:1.2;font-variant-numeric:tabular-nums}
.review-error{background:#fce8e7;color:#9b2424}
.review-warning{background:#fff3dc;color:#804b00}
.review-muted{color:#536174;font-size:14px}
.review-checks{display:flex;flex-wrap:wrap;gap:8px 18px;list-style:none;padding:0}
.review-summary a{color:#1555a1;text-underline-offset:2px}
.review-files th:not(:first-child),.review-files td:not(:first-child),.review-rules td:nth-child(2){text-align:right}
.review-summary td:nth-child(3){font-family:inherit}
.review-rules td:first-child strong{display:block}
tr:target{outline:2px solid #1555a1;outline-offset:-2px;background:#e8f0fe}
@media(max-width:600px){.review-summary{padding:12px}.review-card strong{font-size:22px}}
"""
