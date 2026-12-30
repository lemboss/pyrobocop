"""Строгие проверки исходников. Инструменты запускаются независимо."""

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from importlib import metadata
from pathlib import Path

from pyrobocop import analysis, debtmap, diagnostics, policy, pythonic_extractor
from pyrobocop.external_tools import binary

PROFILES = {
    "ruff": "ALL + preview, strict-compatible, без noqa и исправлений",
    "flake8": "E,F,W,C90,TAE,R; без noqa, strict-compatible (исключён W503)",
    "wemake": "все WPS-правила установленного плагина",
    "pylint": "все встроенные правила и доступные штатные расширения (--enable=all)",
    "mypy": "strict + дополнительные проверки Any и опциональные error codes",
    "pyright": "strict + дополнительные диагностические правила",
    "basedpyright": "all",
    "import_linter": "все контракты проекта",
    "tach": "check --exact + check-external",
    "semgrep": "все правила выбранных конфигураций, без метрик",
    "bandit": "все стандартные тесты, все уровни серьёзности и confidence",
    "codeql": "Python security-and-quality (или явно заданный набор запросов)",
    "debtmap": "Python, Unified JSON v4, все приоритеты, минимальный score=0",
    "pythonic_extractor": "локальная AST-реализация девяти идиом из исследования PythonicExtractor",
}

MYPY_CODES = (
    "deprecated", "exhaustive-match", "explicit-override", "ignore-without-code",
    "mutable-override", "possibly-undefined", "redundant-expr", "redundant-self",
    "truthy-bool", "truthy-iterable", "unimported-reveal", "unused-awaitable",
    "unused-ignore",
)
PYRIGHT_EXTRA = (
    "reportUnnecessaryTypeIgnoreComment", "reportUnreachable",
    "reportMissingSuperCall", "reportImplicitOverride", "reportUnusedCallResult",
    "reportImplicitStringConcatenation", "reportUninitializedInstanceVariable",
)
INCOMPLETE = {"error", "unavailable", "not_configured"}


class Unavailable(Exception):
    """Исполняемый файл анализатора отсутствует."""


class NotConfigured(Exception):
    """Проекту не хватает обязательной конфигурации."""


class CommandError(Exception):
    """Ошибка запуска или завершения анализатора."""


def run(command, args, root, timeout, allowed=(0, 1)):
    argv = [*binary((command,)), *map(str, args)]
    try:
        result = subprocess.run(
            argv, cwd=root, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout, check=False,
            env={**os.environ, "NO_COLOR": "1", "PYTHONUTF8": "1"},
        )
    except FileNotFoundError as error:
        raise Unavailable(f"Команда {command} не найдена") from error
    except subprocess.TimeoutExpired as error:
        raise CommandError(f"{command}: превышен тайм-аут {timeout} с") from error
    except OSError as error:
        raise CommandError(f"{command}: {error}") from error
    if result.returncode not in allowed:
        raise CommandError(
            f"{command}: код {result.returncode}: "
            f"{(result.stderr or result.stdout).strip()}"
        )
    return result


def payload(result, format="json"):
    if format == "lines":
        return [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    if format == "text":
        return result.stdout
    return json.loads(result.stdout)


def pylint_extensions():
    """Находим штатные регистрируемые расширения установленного Pylint."""
    try:
        distribution = metadata.distribution("pylint")
    except metadata.PackageNotFoundError:
        return []
    found = []
    for path in distribution.files or []:
        if path.parts[:-1] != ("pylint", "extensions") or path.suffix != ".py":
            continue
        tree = ast.parse(distribution.locate_file(path).read_text(encoding="utf-8"))
        if any(isinstance(node, ast.FunctionDef) and node.name == "register"
               for node in tree.body):
            found.append(f"pylint.extensions.{path.stem}")
    return sorted(found)


def pylint_args(work):
    rcfile = work / "pylintrc"
    rcfile.write_text("[MAIN]\n", encoding="utf-8")
    args = [
        f"--rcfile={rcfile}", "--output-format=json", "--reports=n",
        f"--max-line-length={policy.LINE_LENGTH}",
        "--score=n", "--persistent=n",
    ]
    extensions = pylint_extensions()
    if extensions:
        args.append("--load-plugins=" + ",".join(extensions))
    return [*args, "--enable=all"]


def lint(tool, paths, root, work, options):
    limits = policy.thresholds(options)
    complexity = limits["max_cyclomatic"]
    annotation = limits["max_annotation_depth"]
    length = limits["max_line_length"]
    args = {
        "ruff": ["check", "--isolated", "--no-cache", "--select", "ALL",
                 "--preview", "--ignore-noqa", "--ignore", ",".join(policy.RUFF_IGNORE),
                 "--line-length", str(length), "--config",
                 f"lint.mccabe.max-complexity = {complexity}", "--output-format", "json"],
        "flake8": ["--isolated", "--select=E,F,W,C90,TAE,R",
                   "--ignore=" + ",".join(policy.FLAKE8_IGNORE),
                   f"--max-line-length={length}", f"--max-complexity={complexity}",
                   f"--radon-max-cc={complexity}", f"--max-annotations-complexity={annotation}",
                   "--disable-noqa", "--jobs=1"],
        "wemake": ["--isolated", "--select=WPS", "--ignore=",
                   "--require-plugins=wemake-python-styleguide", f"--max-line-length={length}",
                   "--disable-noqa", "--jobs=1"],
        "bandit": ["-q", "-f", "json", "--ignore-nosec", "--severity-level=all", "--confidence-level=all"],
    }
    if tool == "pylint":
        args[tool] = pylint_args(work)
    command = "flake8" if tool == "wemake" else tool
    if command == "flake8":
        args[tool].append("--format=%(path)s\t%(row)d\t%(col)d\t%(code)s\t%(text)s")
    allowed = tuple(range(32)) if tool == "pylint" else (0, 1)
    result = run(command, [*args[tool], *paths], root, options.analyzer_timeout, allowed)
    if tool == "wemake" and "required plugins were not installed" in (
        result.stdout + result.stderr
    ).lower():
        raise Unavailable((result.stdout + result.stderr).strip())
    data = payload(result, "text" if command == "flake8" else "json")
    parser = diagnostics.flake8 if command == "flake8" else getattr(diagnostics, tool)
    findings = parser(data, root)
    if tool == "bandit" and data.get("errors"):
        return findings, data, "error", json.dumps(data["errors"], ensure_ascii=False)
    if result.returncode and not findings:
        return findings, data, "error", (result.stderr or "Нет диагностик при ненулевом коде").strip()
    return findings, data, "ok", result.stderr.strip() if tool in {"ruff", "pylint"} else ""


def typecheck(tool, paths, root, work, options):
    if tool == "mypy":
        config = work / "mypy.ini"
        config.write_text("[mypy]\n", encoding="utf-8")
        args = [
            "--config-file", config, "--strict", "--warn-unreachable",
            "--strict-equality-for-none", "--disallow-any-expr", "--disallow-any-explicit",
            "--disallow-any-decorated", "--disallow-any-unimported",
            "--output=json", "--cache-dir", work / "mypy-cache",
            *(f"--enable-error-code={code}" for code in MYPY_CODES),
        ]
    else:
        config = work / "pyrightconfig.json"
        settings = {
            "typeCheckingMode": "all" if tool == "basedpyright" else "strict",
            "enableTypeIgnoreComments": False,
            "executionEnvironments": [{"root": str(root), "extraPaths": [
                str(root / "src")
            ] if (root / "src").is_dir() else []}],
        }
        if tool == "pyright":
            settings.update({key: "error" for key in PYRIGHT_EXTRA})
        config.write_text(json.dumps(settings), encoding="utf-8")
        args = ["--project", config, "--pythonpath", sys.executable, "--outputjson"]
    result = run(tool, [*args, *paths], root, options.analyzer_timeout)
    data = payload(result, "lines" if tool == "mypy" else "json")
    if tool != "mypy" and data.get("summary", {}).get("filesAnalyzed") == 0:
        return [], data, "error", "Проверка типов не проанализировала ни одного файла"
    parser = diagnostics.mypy if tool == "mypy" else diagnostics.pyright
    findings = parser(data, root)
    if result.returncode and not findings:
        return findings, data, "error", (result.stderr or "Нет диагностик при ненулевом коде").strip()
    return findings, data, "ok", result.stderr.strip()


def local_path(value, root):
    """Сначала разрешаем путь относительно каталога запуска, затем проекта."""
    path = Path(value).expanduser()
    if not path.is_absolute() and not path.exists():
        path = root / path
    return path.resolve()


def required_config(value, root, flag, *, allow_directory=False):
    if value is None:
        raise NotConfigured(f"Укажите {flag} с путём к конфигурации")
    path = local_path(value, root)
    if not (path.is_file() or (allow_directory and path.is_dir())):
        raise CommandError(f"{flag}: конфигурация не найдена или неверный тип пути: {path}")
    return path


def import_linter(root, options):
    config = required_config(options.import_linter_config, root, "--import-linter-config")
    result = run("lint-imports", ["--config", config, "--no-cache"], root,
                 options.analyzer_timeout)
    output = result.stdout + result.stderr
    match = re.search(r"Contracts:\s*(\d+)\s+kept,\s*(\d+)\s+broken", output, re.IGNORECASE)
    if not match:
        raise CommandError(output.strip() or "Нет итогов проверки контрактов")
    kept, broken = map(int, match.groups())
    if not kept and not broken:
        raise NotConfigured("В конфигурации нет проверяемых контрактов")
    names = re.findall(r"^[ \t]*(.*?)[ \t]+BROKEN[ \t]*$", output, re.MULTILINE)
    findings = [
        diagnostics.Finding("broken-contract", "error", name)
        for name in names
    ]
    if broken and len(findings) != broken:
        findings = [diagnostics.Finding("broken-contract", "error", output.strip())]
    return findings, {"stdout": result.stdout, "stderr": result.stderr,
                      "kept": kept, "broken": broken}, "ok", output.strip()


def tach_snapshot(root, work, config):
    """Tach ищет конфиг в корне; не устанавливаем его в исходный проект."""
    if config.suffix not in {".toml", ".yml", ".yaml"}:
        raise CommandError("--tach-config: ожидается файл TOML или YAML")
    source = work / "source"

    def raise_error(error):
        raise error

    for folder, directories, files in os.walk(root, onerror=raise_error):
        directories[:] = [name for name in directories if name not in analysis.EXCLUDED]
        directory = Path(folder)
        destination = source / directory.relative_to(root)
        destination.mkdir(parents=True, exist_ok=True)
        for name in files:
            path = directory / name
            if (
                path.suffix in {".py", ".pyi"}
                or name in {"pyproject.toml", "setup.cfg", ".gitignore", "tach.domain.toml"}
                or (name.startswith("requirements") and path.suffix == ".txt")
            ):
                shutil.copyfile(path, destination / name)
    filename = "tach.toml" if config.suffix == ".toml" else "tach.yml"
    shutil.copyfile(config, source / filename)
    return source


def tach(root, work, options):
    config = required_config(options.tach_config, root, "--tach-config")
    source = tach_snapshot(root, work, config)
    results = {}
    findings = []
    errors = []
    for name, args in (
        ("check", ["check", "--exact"]),
        ("check-external", ["check-external"]),
    ):
        try:
            result = run("tach", args, source, options.analyzer_timeout)
        except CommandError as error:
            errors.append(str(error))
            continue
        output = result.stdout + result.stderr
        results[name] = {"stdout": result.stdout, "stderr": result.stderr,
                         "exit_code": result.returncode}
        if result.returncode:
            # Tach не предоставляет стабильный JSON для этих проверок.
            # Не выдаём произвольный сбой процесса за нарушение архитектуры.
            lines = [line.strip() for line in output.splitlines() if "❌" in line]
            if lines:
                findings.extend(tach_finding(name, line, source) for line in lines)
            else:
                errors.append(output.strip() or f"tach {name}: код 1")
    detail = "\n".join(
        f"tach {name}:\n{entry['stdout']}{entry['stderr']}".strip()
        for name, entry in results.items()
    )
    return findings, results, "error" if errors else "ok", "\n".join([detail, *errors]).strip()


def tach_finding(name, line, root):
    location = re.search(r"([^\n]+?)\[L(\d+)\]:\s*(.*)", line.removeprefix("❌").strip())
    if location:
        filename, row, message = location.groups()
        return diagnostics.finding(root, name, "error", message, filename, row)
    return diagnostics.Finding(name, "error", line)


def semgrep(paths, root, options):
    if not options.semgrep_config:
        raise NotConfigured("Укажите --semgrep-config PATH_OR_REGISTRY")
    # Не скачиваем правила и не обращаемся к Registry без явного выбора.
    configs = []
    for value in options.semgrep_config:
        path = local_path(value, root)
        if path.is_file() or path.is_dir():
            configs.append(str(path))
        elif value == "auto" or value.startswith(("p/", "r/", "s/", "https://", "http://")):
            configs.append(value)
        else:
            raise CommandError(f"--semgrep-config: конфигурация не найдена: {path}")
    result = run(
        "semgrep", ["scan", "--json", "--metrics=off", "--disable-version-check",
                    "--no-git-ignore", "--disable-nosem", "--strict",
                    *(arg for value in configs for arg in ("--config", value)), *paths],
        root, options.analyzer_timeout, allowed=(0, 1, 2, 3, 4, 5, 7, 8, 13, 14),
    )
    data = payload(result)
    findings = diagnostics.semgrep(data, root)
    errors = data.get("errors", [])
    detail = json.dumps(errors, ensure_ascii=False) if errors else result.stderr.strip()
    scanned = data.get("paths", {}).get("scanned")
    if scanned is not None:
        expected = {diagnostics.relative(path, root) for path in paths}
        checked = {diagnostics.relative(path, root) for path in scanned}
        missed = sorted(expected - checked)
        if missed:
            detail = (detail + "\nSemgrep не проверил " + str(len(missed)) +
                      " файлов: " + ", ".join(missed)).strip()
            return findings, data, "error", detail
    status = "error" if errors or result.returncode not in (0, 1) else "ok"
    if status == "error" and not detail:
        detail = f"Semgrep завершился с кодом {result.returncode} без объяснения"
    return findings, data, status, detail


def source_snapshot(paths, root, work):
    """Копируем только выбранные .py без сборки и записи в проект."""
    source = work / "source"
    source.mkdir()
    for path in paths:
        destination = source / path.relative_to(root)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
    return source


def debtmap_analysis(paths, root, work, options):
    source = source_snapshot(paths, root, work)
    output = work / "debtmap.json"
    result = run("debtmap", [
        "analyze", ".", "--languages", "python", "--format", "json",
        "--output", output, "--no-tui", "--min-priority", "low", "--min-score", "0",
    ], source, options.analyzer_timeout, allowed=(0,))
    data = json.loads(output.read_text(encoding="utf-8"))
    selected = {path.relative_to(root).as_posix() for path in paths}
    findings, errors = debtmap.normalize(data, source, selected)
    details = [result.stderr.strip(), *errors]
    return findings, data, "error" if errors else "ok", "\n".join(filter(None, details))


def codeql(paths, root, work, options):
    source = source_snapshot(paths, root, work)
    database = work / "database"
    output = work / "results.sarif"
    suite = options.codeql_suite or [
        "codeql/python-queries:codeql-suites/python-security-and-quality.qls"
    ]
    suite = [
        str(Path(value).resolve()) if Path(value).exists() else
        str((root / value).resolve()) if (root / value).exists() else value
        for value in suite
    ]
    run("codeql", ["database", "create", database, "--language=python",
                   "--build-mode=none", f"--source-root={source}"],
        work, options.analyzer_timeout, allowed=(0,))
    run("codeql", ["database", "analyze", database, *suite, "--format=sarifv2.1.0",
                   f"--output={output}"], work, options.analyzer_timeout, allowed=(0,))
    data = json.loads(output.read_text(encoding="utf-8"))
    failures = [
        item for result in data["runs"] for item in result.get("invocations", [])
        if item.get("executionSuccessful") is False
    ]
    detail = "\n".join(
        message for item in failures
        for notice in item.get("toolExecutionNotifications", [])
        if (message := notice.get("message", {}).get("text")
            or notice.get("message", {}).get("markdown"))
    )
    if failures and not detail:
        detail = "CodeQL сообщил об ошибке выполнения без описания причины"
    return (diagnostics.sarif(data, source), data, "error" if failures else "ok",
            detail)


def analyze(tool, paths, target, options):
    profile = PROFILES[tool]
    root = (target if target.is_dir() else target.parent).resolve()
    paths = [path.resolve() for path in paths]
    if tool in {"tach", "import_linter"} and target.is_file():
        return diagnostics.Report(tool, "not_applicable", profile,
                                  detail="Нужен путь к корню проекта")
    if not paths:
        return diagnostics.Report(tool, "not_applicable", profile,
                                  detail="Нет успешно разобранных файлов")
    try:
        with tempfile.TemporaryDirectory(prefix="pyrobocop-") as folder:
            work = Path(folder)
            if tool in {"ruff", "flake8", "wemake", "pylint", "bandit"}:
                result = lint(tool, paths, root, work, options)
            elif tool in {"mypy", "pyright", "basedpyright"}:
                result = typecheck(tool, paths, root, work, options)
            elif tool == "import_linter":
                result = import_linter(root, options)
            elif tool == "tach":
                result = tach(root, work, options)
            elif tool == "semgrep":
                result = semgrep(paths, root, options)
            elif tool == "debtmap":
                result = debtmap_analysis(paths, root, work, options)
            elif tool == "pythonic_extractor":
                result = pythonic_extractor.analyze(paths, root)
            elif tool == "codeql":
                result = codeql(paths, root, work, options)
        findings, native, status, detail = result
        return diagnostics.Report(tool, status, profile, findings, detail, native, root=root)
    except Unavailable as error:
        return diagnostics.Report(tool, "unavailable", profile, detail=str(error))
    except NotConfigured as error:
        return diagnostics.Report(tool, "not_configured", profile, detail=str(error))
    except (CommandError, OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, SyntaxError) as error:
        return diagnostics.Report(
            tool, "error", profile,
            detail=str(error) or "Исключение без описания причины",
        )
