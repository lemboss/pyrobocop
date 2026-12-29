"""Нормализованные диагностические отчёты независимых анализаторов."""

import csv
import html
import json
from collections import Counter
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from urllib.parse import unquote, urlsplit

from pyrobocop import sarif_export


@dataclass(frozen=True)
class Finding:
    rule: str
    severity: str
    message: str
    file: str = ""
    line: int = 0
    column: int = 0
    properties: dict = field(default_factory=dict)
    kind: str = "fail"

    @property
    def is_perfume(self):
        return self.kind == "informational" and self.properties.get("category") == "code_perfume"


@dataclass
class Report:
    tool: str
    status: str
    profile: str
    findings: list[Finding] = field(default_factory=list)
    detail: str = ""
    native: object = None
    root: Path | None = None

    def summary(self):
        return {
            "tool": self.tool,
            "status": self.status,
            "profile": self.profile,
            "count": len(self.findings),
            "warning_count": sum(f.kind == "fail" for f in self.findings),
            "perfume_count": sum(f.is_perfume for f in self.findings),
            "observation_count": sum(f.kind != "fail" and not f.is_perfume for f in self.findings),
            "by_rule": dict(sorted(Counter(f.rule for f in self.findings).items())),
            "by_severity": dict(sorted(Counter(f.severity for f in self.findings).items())),
            "by_file": dict(sorted(Counter(f.file for f in self.findings if f.file).items())),
            "detail": self.detail,
        }

    def document(self):
        findings = [asdict(item) for item in self.findings]
        for item in findings:
            if not item["properties"]:
                del item["properties"]
        return {**self.summary(), "findings": findings}


def relative(filename, root):
    if not filename:
        return ""
    path = Path(filename)
    absolute = path if path.is_absolute() else root / path
    try:
        return absolute.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(absolute)


def finding(root, rule, severity, message, filename="", line=0, column=0):
    return Finding(
        str(rule or "unknown"), str(severity), str(message),
        relative(filename, root), int(line or 0), int(column or 0),
    )


def ruff(data, root):
    return [
        finding(root, item["code"], item.get("severity", "warning"), item["message"],
                item["filename"], item["location"]["row"], item["location"]["column"])
        for item in data
    ]


def pylint(data, root):
    return [
        finding(root, item["message-id"], item.get("type", "warning"), item["message"],
                item.get("abspath") or item["path"], item["line"], item["column"] + 1)
        for item in data
    ]


def flake8(data, root):
    result = []
    for line in data.splitlines():
        if not line.strip():
            continue
        path, row, column, code, message = line.split("\t", 4)
        result.append(finding(root, code, "warning", message, path, row, column))
    return result


def mypy(data, root):
    return [
        finding(root, item.get("code"), item["severity"], item["message"],
                item.get("file"), item.get("line"), (item["column"] + 1) if item.get("column") is not None else 0)
        for item in data
    ]


def pyright(data, root):
    return [
        finding(root, item.get("rule"), item["severity"], item["message"], item["file"],
                item["range"]["start"]["line"] + 1, item["range"]["start"]["character"] + 1)
        for item in data["generalDiagnostics"]
    ]


def bandit(data, root):
    return [
        finding(root, item["test_id"], item["issue_severity"].lower(),
                item["issue_text"], item["filename"], item["line_number"],
                item["col_offset"] + 1 if item.get("col_offset") is not None else 0)
        for item in data["results"]
    ]


def semgrep(data, root):
    return [
        finding(root, item["check_id"], item["extra"]["severity"].lower(),
                item["extra"]["message"], item["path"], item["start"]["line"],
                item["start"]["col"])
        for item in data["results"]
    ]


def sarif_rule(run, item):
    rules = run.get("tool", {}).get("driver", {}).get("rules", [])
    index = item.get("ruleIndex", -1)
    rule_id = item.get("ruleId")
    rule = next((rule for rule in rules if rule_id and rule.get("id") == rule_id), {})
    if not rule and isinstance(index, int) and 0 <= index < len(rules):
        rule = rules[index]
    default_level = rule.get("defaultConfiguration", {}).get("level", "warning")
    if item.get("kind", "fail") != "fail":
        default_level = "none"
    return rule_id or rule.get("id"), item.get("level", default_level)


def sarif(data, root):
    result = []
    for run in data["runs"]:
        for item in run.get("results", []):
            rule, severity = sarif_rule(run, item)
            locations = item.get("locations", [])
            physical = locations[0].get("physicalLocation", {}) if locations else {}
            artifact = physical.get("artifactLocation", {})
            region = physical.get("region", {})
            uri = urlsplit(artifact.get("uri", ""))
            normalized = finding(
                root, rule, severity,
                item["message"].get("text", item["message"].get("markdown", "")),
                unquote(uri.path), region.get("startLine", 0), region.get("startColumn", 0),
            )
            # Не превращаем информационные результаты или успешные проверки в ошибки.
            kind = item.get("kind", "fail")
            if kind == "fail" and severity == "none":
                kind = "informational"
            result.append(replace(normalized, kind=kind))
    return result


def finding_label(item):
    category = item.properties.get("category")
    if category == "policy_excluded":
        return "Исключено политикой"
    if category == "contested_perfume":
        return "Спорный Code Perfume"
    if item.is_perfume:
        return "Code Perfume"
    return item.kind if item.kind != "fail" else item.severity


def render(report, *, details=True, original=False):
    count = len(report.findings) if report.findings or report.status == "ok" else "нет данных"
    suffix = " (исходный отчёт)" if original else ""
    print(f"\n{report.tool} = {count} [{report.status}]{suffix}")
    print(f"  Профиль: {report.profile}")
    if report.detail:
        print(f"  {report.detail}")
    summary = report.summary()
    if summary["perfume_count"] or summary["observation_count"]:
        print(f"  Code Perfumes: {summary['perfume_count']}; "
              f"наблюдений: {summary['observation_count']}")
    if summary["by_rule"]:
        print("  По правилам: " + ", ".join(
            f"{rule}={count}" for rule, count in summary["by_rule"].items()
        ))
    if summary["by_severity"]:
        print("  Серьёзность: " + ", ".join(
            f"{level}={count}" for level, count in summary["by_severity"].items()
        ))
    if not details:
        return
    for item in report.findings:
        location = f"{item.file}:{item.line}:{item.column} " if item.file else ""
        label = finding_label(item)
        sources = ", ".join(item.properties.get("sources", []))
        origin = f" ({sources})" if sources else ""
        print(f"  {location}[{label}] {item.rule} {item.message}{origin}")
        if item.properties.get("conflictReason"):
            print(f"    {item.properties['conflictReason']}")


def save(reports, directory, *, resolved=None):
    reports = list(reports)
    if resolved is None:
        from pyrobocop.reconciliation import resolve
        resolved = resolve(reports)
    directory.mkdir(parents=True, exist_ok=True)
    for report in reports:
        dump(directory / f"{report.tool}.json", report.document())
        sarif = sarif_export.document([report])
        if report.native is not None:
            dump(directory / f"{report.tool}.raw.json", report.native)
            if report.tool == "codeql":
                sarif = report.native
        dump(directory / f"{report.tool}.sarif", sarif)
    dump(directory / "summary.json", [report.summary() for report in reports])
    dump(directory / "report.sarif", sarif_export.document(reports))
    save_csv(reports, directory / "findings.csv")
    dump(directory / "unified.json", resolved.document())
    dump(directory / "unified.sarif", sarif_export.document([resolved.report]))
    save_csv([resolved.report], directory / "unified.csv", unified=True)
    save_html(reports, directory / "report.html", resolved)


def csv_cell(value):
    # Не превращаем текст сообщения из исходников в формулу при открытии CSV.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def save_csv(reports, path, *, unified=False):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        header = ["tool", "status", "rule", "severity", "file", "line", "column", "message",
                  "kind", "category"]
        if unified:
            header += ["sources", "evidence", "conflict_reason", "conflicting_evidence"]
        writer.writerow(header)
        for report in reports:
            for item in report.findings:
                cells = [
                    report.tool, report.status, item.rule, item.severity,
                    item.file, item.line, item.column, item.message,
                    item.kind, item.properties.get("category", ""),
                ]
                if unified:
                    cells += [
                        ", ".join(item.properties.get("sources", [])),
                        json.dumps(item.properties.get("evidence", []), ensure_ascii=False),
                        item.properties.get("conflictReason", ""),
                        json.dumps(item.properties.get("conflictingEvidence", []), ensure_ascii=False),
                    ]
                writer.writerow(map(csv_cell, cells))


def html_evidence(item):
    data = item.properties
    sources = ", ".join(data.get("sources", []))
    lines = []
    for member in [*data.get("evidence", []), *data.get("conflictingEvidence", [])]:
        description = (
            f"{member['tool']} · {member['rule']} · {member['severity']} · "
            f"{member['file']}:{member['line']}:{member['column']} — {member['message']}"
        )
        lines.append(f"<li>{html.escape(description)}</li>")
    reason = html.escape(data.get("conflictReason", ""))
    disagreement = "<p>Анализаторы дали разные значения сложности.</p>" if data.get("measurementDisagreement") else ""
    return (f'<td><details class="evidence"><summary>{html.escape(sources)}</summary>'
            f"<p>{reason}</p>{disagreement}<ul>{''.join(lines)}</ul></details></td>")


def html_section(report, *, unified=False):
    escape = html.escape
    summary = report.summary()
    counts = ", ".join(f"{key}: {value}" for key, value in summary["by_rule"].items())
    rows = []
    for item in report.findings:
        contested = item.properties.get("category") == "contested_perfume"
        excluded = item.properties.get("category") == "policy_excluded"
        label = finding_label(item)
        cells = (item.file, f"{item.line}:{item.column}" if item.line else "—",
                 item.rule, label, item.message)
        css = ' class="contested"' if contested or excluded else ' class="perfume"' if item.is_perfume else ""
        evidence = html_evidence(item) if unified else ""
        rows.append(f"<tr{css}>" + "".join(f"<td>{escape(str(cell))}</td>" for cell in cells) + evidence + "</tr>")
    extra_header = "<th>Источники и обоснование</th>" if unified else ""
    name = "Единый отчёт" if unified else report.tool
    opened = " open" if unified else ""
    contested_count = sum(f.properties.get("category") == "contested_perfume" for f in report.findings)
    excluded_count = sum(f.properties.get("category") == "policy_excluded" for f in report.findings)
    observations = summary["observation_count"] - contested_count - excluded_count
    conflict_label = f" · {contested_count} спорных · {excluded_count} исключённых" if unified else ""
    return (
        f"<details{opened}><summary>{escape(name)} — {escape(report.status)}"
        f" · {summary['warning_count']} замечаний"
        f" · {summary['perfume_count']} Code Perfumes"
        f" · {observations} наблюдений{conflict_label}</summary>"
        f"<p>{escape(report.profile)}</p><p>{escape(counts)}</p>"
        f"<pre>{escape(report.detail)}</pre>"
        "<div class=table><table><thead><tr><th>Файл</th><th>Позиция</th>"
        f"<th>Правило</th><th>Уровень</th><th>Сообщение</th>{extra_header}</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div></details>"
    )


def save_html(reports, path, resolved):
    summary = resolved.summary()
    sections = "".join(html_section(report) for report in reports)
    decisions = "".join(
        f"<li>{html.escape(item['tool'])}: {html.escape(', '.join(item['keep']))}"
        f" — {html.escape(item['reason'])} "
        f"(исключены: {html.escape(', '.join(item['exclude']) or 'нет')}; "
        f"контекстные исключения: {html.escape(', '.join(item.get('conditional_exclude', [])) or 'нет')})</li>"
        for item in resolved.policy["decisions"]
    )
    limits = html.escape(", ".join(f"{key}={value}" for key, value in resolved.policy["thresholds"].items()))
    path.write_text(
        '<!doctype html><html lang="ru"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>Pyrobocop — статический анализ</title><style>'
        'body{font:15px system-ui,sans-serif;max-width:1280px;margin:32px auto;padding:0 20px;'
        'background:#f7f8fa;color:#172033}h1{font-size:28px}details{background:#fff;'
        'border:1px solid #dfe3e9;border-radius:10px;padding:16px;margin:16px 0}'
        'summary{font-size:18px;font-weight:600;cursor:pointer}pre{white-space:pre-wrap;'
        'overflow-wrap:anywhere}table{border-collapse:collapse;width:100%;text-align:left}'
        'th,td{padding:10px;border-bottom:1px solid #dfe3e9;vertical-align:top;'
        'overflow-wrap:anywhere}th{background:#edf1f5}.table{overflow-x:auto}'
        'td:nth-child(3){font-family:monospace}.perfume{background:#e8f5e9;color:#176435}'
        '.contested{background:#fff3dc;color:#804b00}.evidence{padding:4px;margin:0}'
        '.evidence summary{font-size:14px}.evidence ul{padding-left:16px}'
        '</style></head><body>'
        f'<h1>Pyrobocop — статический анализ</h1><p>Анализаторов: {len(reports)}. '
        f'Уникальных замечаний: {summary["warning_count"]}. '
        f'Исходных: {summary["raw_warning_count"]}; повторов: {summary["duplicate_warning_count"]}; '
        f'исключено политикой: {summary["excluded_warning_count"]}. '
        f'Code Perfumes: {summary["perfume_count"]}; спорных: {summary["contested_perfume_count"]}. '
        f'Наблюдений: {summary["observation_count"]}. Расхождений сложности: {summary["measurement_disagreement_count"]}. '
        f'Неполных проверок: {summary["incomplete_count"]}.</p>'
        f'<details><summary>Политика strict-compatible</summary><p>{limits}</p><ul>{decisions}</ul></details>'
        f'{html_section(resolved.report, unified=True)}<h2>Исходные отчёты</h2>'
        f'{sections}</body></html>', encoding="utf-8",
    )


def dump(path, document):
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
