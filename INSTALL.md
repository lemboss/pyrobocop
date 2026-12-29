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

Файл `requirements.txt` устанавливает Pyrobocop из текущего каталога, закреплённые версии его прямых зависимостей и набор `tools`: ccloc для подсчёта строк, coverage.py, mutmut и mypy для создания внешних отчётов, Pylint для проверки по флагу `--pylint`. jscpd и Ruff нужны для обычного анализа и входят в прямые зависимости. Установка `python -m pip install .` включает действующие показатели и проверку стиля `--style`; для Pylint дополнительно установите `python -m pip install '.[tools]'`. Оба способа не требуют режима редактирования и работают с pip 21.2.3.

## Запуск

После активации окружения на macOS или Linux:

```bash
pyrobocop путь/к/проекту
pyrobocop путь/к/проекту --all -v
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
