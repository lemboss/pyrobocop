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

Файл `requirements.txt` устанавливает Pyrobocop из текущего каталога в режиме редактирования и закреплённые версии его прямых зависимостей. Для установки обычного пакета без режима редактирования можно выполнить `python -m pip install .`.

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
python -m pip install -e ".[test]"
python -m unittest discover -s tests -v
```
