# Установка Pyrobocop

Нужны Python 3.10 или новее и доступ к репозиторию. Все команды выполняются из каталога, где находятся `requirements.txt` и `pyproject.toml`.

## macOS и Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pyrobocop --help
```

## Windows PowerShell

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pyrobocop --help
```

Файл `requirements.txt` устанавливает Pyrobocop, закреплённые runtime-зависимости и наборы `tools` (ccloc, coverage.py, mutmut, mypy, Pylint) и `analyzers` (Wemake, Pyright, Basedpyright, Import Linter, Tach, Semgrep, Bandit). Для установки только обычных метрик и Ruff используйте `python -m pip install .`; для полного набора без установки из requirements — `python -m pip install '.[tools,analyzers]'`.

Pyright может требовать Node.js либо подготовленный CLI. Semgrep и Tach зависят от доступности совместимых сборок на вашей платформе. CodeQL CLI и Python query packs устанавливаются отдельно из [официального bundle](https://docs.github.com/en/code-security/concepts/code-scanning/codeql/codeql-cli) при наличии права на использование. Проверьте `codeql version`. Для Semgrep необходимы локальные или явно выбранные правила; для Tach и Import Linter — архитектурная конфигурация анализируемого проекта. Подробнее — [строгие анализаторы](README.md#строгие-статические-анализаторы).

Debtmap устанавливается отдельно: установите [официальный CLI](https://github.com/iepathos/debtmap) с поддержкой Unified JSON 4.0, например через Rust/Cargo:

```bash
cargo install debtmap
debtmap --version
```

Убедитесь, что `debtmap` доступен в PATH. Pyrobocop не загружает его автоматически. `--pythonic-extractor` — встроенная локальная реализация каталога идиом на AST; дополнительных пакетов не требует.

## Запуск

После активации окружения на macOS или Linux:

```bash
pyrobocop путь/к/проекту
pyrobocop путь/к/проекту --all -v --report-dir quality-reports
```

В Windows PowerShell без активации окружения:

```powershell
.\.venv\Scripts\python.exe -m pyrobocop путь\к\проекту
```

Пороги автоматически читаются из `pyrobocop.toml` в переданной директории или рядом с переданным файлом. Их формат описан в [README.md](README.md#конфигурация).

Для запуска тестов дополнительно установите тестовые зависимости:

```bash
python -m pip install ".[test]"
python -m unittest discover -s tests -v
```
