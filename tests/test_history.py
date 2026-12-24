"""Проверки показателя изменений по истории Git."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from pyrobocop import history

try:
    from hamcrest import assert_that, equal_to
except ImportError:
    from tests.matchers import assert_that, equal_to


class TestHistory(unittest.TestCase):
    """Проверяет частоту и объём изменений файла."""

    def test_two_commits_show_churn_and_months(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "sample.py"
            subprocess.run(
                ["git", "init", "-q", str(root)], check=True, timeout=10
            )
            path.write_text("value = 7\n", encoding="utf-8")
            self.commit(root, "2024-01-03T12:00:00+00:00")
            path.write_text("value = 9\nother = 3\n", encoding="utf-8")
            self.commit(root, "2024-02-05T12:00:00+00:00")
            assert_that(
                history.volatility(path),
                equal_to(
                    {
                        "commits": 2,
                        "changed_lines": 4,
                        "first": "2024-01-03",
                        "last": "2024-02-05",
                        "months": {"2024-01": 1, "2024-02": 1},
                    }
                ),
            )

    def test_file_outside_git_has_no_data(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text("value = 7\n", encoding="utf-8")
            assert_that(history.volatility(path), equal_to("нет данных"))

    def commit(self, root, date):
        environment = dict(
            os.environ, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date
        )
        subprocess.run(
            ["git", "-C", str(root), "add", "sample.py"],
            check=True,
            timeout=10,
        )
        subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "-c",
                "user.name=Sample",
                "-c",
                "user.email=sample@example.org",
                "commit",
                "-qm",
                "sample",
            ],
            check=True,
            timeout=10,
            env=environment,
        )
