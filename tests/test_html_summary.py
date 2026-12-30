"""Проверки человекочитаемого HTML-отчёта."""

import re
import tempfile
import unittest
from pathlib import Path

from pyrobocop import diagnostics, html_summary, reconciliation


class TestHtmlSummary(unittest.TestCase):
    def test_incomplete_check_shows_escaped_reason_in_overview(self):
        report = diagnostics.Report(
            "semgrep", "error", "strict", detail="Тайм-аут <sample.py>"
        )
        overview = html_summary.render(reconciliation.resolve([report]))
        self.assertIn(
            "semgrep</strong> — сбой или частичный результат: Тайм-аут &lt;sample.py&gt;",
            overview,
        )

    def test_summary_counts_only_reconciled_violations(self):
        findings = [
            diagnostics.Finding(
                "E501", "error", "Line too long (91 > 79)", "a.py", 1, 1
            ),
            diagnostics.Finding("D203", "warning", "Blank line", "a.py", 2, 1),
            diagnostics.Finding("F401", "note", "Unused import", "a.py", 3, 1),
        ]
        reports = [
            diagnostics.Report("ruff", "ok", "ALL", findings),
            diagnostics.Report(
                "flake8",
                "ok",
                "strict",
                [
                    diagnostics.Finding(
                        "E501",
                        "warning",
                        "Line too long (91 > 79)",
                        "a.py",
                        1,
                        1,
                    ),
                ],
            ),
            diagnostics.Report(
                "mypy",
                "ok",
                "strict",
                [
                    diagnostics.Finding(
                        "assignment", "warning", "Wrong type", "b.py", 1, 1
                    ),
                ],
            ),
            diagnostics.Report(
                "pythonic_extractor",
                "ok",
                "AST",
                [
                    diagnostics.Finding(
                        "pythonic.PE001",
                        "none",
                        "Good",
                        "a.py",
                        4,
                        1,
                        {"category": "code_perfume"},
                        "informational",
                    ),
                    diagnostics.Finding(
                        "pythonic.PE009",
                        "none",
                        "For else",
                        "a.py",
                        5,
                        1,
                        {"category": "code_perfume", "loop_has_break": False},
                        "informational",
                    ),
                    diagnostics.Finding(
                        "observation", "none", "Info", kind="informational"
                    ),
                ],
            ),
            diagnostics.Report("bandit", "unavailable", "ALL"),
            diagnostics.Report("tach", "not_configured", "strict"),
            diagnostics.Report("import_linter", "not_applicable", "strict"),
        ]
        overview = html_summary.render(reconciliation.resolve(reports))
        for label, count in [
            ("Уникальных замечаний", 3),
            ("Ошибок (error)", 1),
            ("Предупреждений (warning)", 1),
            ("Прочих замечаний (note)", 1),
            ("Файлов с замечаниями", 2),
        ]:
            self.assertIn(f"{label}</span><strong>{count}</strong>", overview)
        self.assertIn("Проверка неполная. Найдены замечания", overview)
        self.assertIn("4 из 7", overview)
        self.assertIn("Неполных: <strong>2</strong>", overview)
        self.assertIn("Неприменимых: 1", overview)
        self.assertIn("bandit</strong> — инструмент недоступен", overview)
        self.assertIn("tach</strong> — не настроена", overview)
        self.assertIn("Исходных замечаний: 5", overview)
        self.assertIn("Объединено повторов: 1", overview)
        self.assertIn("Исключено политикой: 1", overview)
        self.assertIn("(Code Perfumes): <strong>1</strong>", overview)
        self.assertIn("Спорные: 1", overview)
        self.assertIn("Наблюдения: 1", overview)
        self.assertNotIn("<code>ruff:D203</code>", overview)
        self.assertIn("Слишком длинные строки", overview)

    def test_priorities_are_sorted_and_have_working_escaped_links(self):
        reports = [
            diagnostics.Report(
                "mypy",
                "ok",
                "strict",
                [
                    diagnostics.Finding(
                        "note-rule", "note", "Note", "a.py", 1, 1
                    ),
                    diagnostics.Finding(
                        "error-rule",
                        "error",
                        "<script>unsafe</script>",
                        "<b>.py",
                        2,
                        1,
                    ),
                    diagnostics.Finding(
                        "note-rule", "note", "Note", "a.py", 3, 1
                    ),
                    diagnostics.Finding("note-rule", "note", "Note"),
                ],
            )
        ]
        with tempfile.TemporaryDirectory() as folder:
            diagnostics.save(reports, Path(folder))
            page = (Path(folder) / "report.html").read_text(encoding="utf-8")
        overview = page.split("<details><summary>Политика", 1)[0]
        self.assertLess(overview.index("&lt;b&gt;.py"), overview.index("a.py"))
        self.assertLess(
            overview.index("<code>mypy:note-rule"),
            overview.index("<code>mypy:error-rule"),
        )
        self.assertIn("Без привязки к файлу", overview)
        self.assertIn("&lt;script&gt;unsafe&lt;/script&gt;", overview)
        self.assertNotIn("<script>", overview)
        self.assertIn('id="unified-findings" open', page)
        self.assertTrue(
            all(
                f'id="{anchor}"' in page
                for anchor in re.findall(r'href="#(finding-\d+)"', overview)
            )
        )

    def test_zero_findings_distinguish_completed_incomplete_and_not_applicable(
        self,
    ):
        for status, expected in [
            ("ok", "В полученных результатах замечаний нет"),
            ("error", "Проверка неполная"),
            ("not_applicable", "Нет применимых проверок"),
        ]:
            with self.subTest(status=status):
                report = diagnostics.Report("mypy", status, "strict")
                overview = html_summary.render(
                    reconciliation.resolve([report])
                )
                self.assertIn(expected, overview)
                self.assertNotIn("Где начать ревью", overview)
                self.assertNotIn("Самые частые причины", overview)

    def test_coverage_distinguishes_zero_from_missing_and_unselected(self):
        resolved = reconciliation.resolve(
            [diagnostics.Report("pyrobocop", "ok", "metrics")]
        )
        metrics = {
            "files": [{"status": "ok"}, {"status": "error"}],
            "project": {
                "coverage_total": {"lines": 0.0, "branches": None},
                "mutation_coverage": None,
            },
        }
        overview = html_summary.render(resolved, metrics)
        self.assertIn(
            "Разобрано исходных файлов</span><strong>1 из 2", overview
        )
        self.assertIn("Покрытие строк (порог 100%)</span><strong>0.00%", overview)
        self.assertIn("Покрытие ветвей</span><strong>нет данных", overview)
        self.assertIn(
            "Мутационное покрытие</span><strong>нет данных", overview
        )
        self.assertNotIn("Покрытие строк", html_summary.render(resolved))

    def test_coverage_card_shows_threshold_without_measurement(self):
        resolved = reconciliation.resolve([
            diagnostics.Report("pyrobocop", "ok", "metrics")
        ])
        metrics = {
            "files": [],
            "project": {"coverage_total": None},
            "thresholds": {"min_coverage": 100},
        }
        self.assertIn(
            "Покрытие строк (порог 100%)</span><strong>нет данных",
            html_summary.render(resolved, metrics),
        )

    def test_project_lines_card_shows_ccloc_total(self):
        resolved = reconciliation.resolve([
            diagnostics.Report("pyrobocop", "ok", "metrics")
        ])
        metrics = {
            "files": [],
            "project": {"project_lines": {
                "files": 1, "lines": 19, "blank": 3,
                "code": 11, "comment": 5,
            }},
        }
        self.assertIn(
            "Всего строк Python</span><strong>19",
            html_summary.render(resolved, metrics),
        )
