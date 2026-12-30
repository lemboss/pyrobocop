# Внешние конфигурации анализаторов

Это примеры для пользователя Pyrobocop, а не установленные конфигурации. Сохраните нужный пример в отдельный файл вне Pyrobocop, адаптируйте его к целевому проекту и передайте путь при запуске. Специфические правила и архитектура не назначаются автоматически.

| Анализатор | Аргумент | Когда обязателен | Формат |
| --- | --- | --- | --- |
| Import Linter | `--import-linter-config` | При выборе `--import-linter` | INI/TOML |
| Tach | `--tach-config` | При выборе `--tach` | TOML/YAML |
| Semgrep | `--semgrep-config` | При выборе `--semgrep` | YAML-файл, каталог правил или явный Registry pack |
| CodeQL | `--codeql-suite` | Необязателен | `.qls`, локальные запросы или query pack |

`--all` и `--analyzers` выбирают все эти инструменты, поэтому для них нужны первые три аргумента. CodeQL без дополнительного аргумента использует стандартный Python security-and-quality suite. Доступность конкретных опций и контрактов зависит от установленной версии анализатора: ссылки ниже ведут к официальным справочникам, а примеры не являются исчерпывающим перечнем всех версий.

В архитектурных примерах используется условный проект с `src`-layout:

```text
project/
├── pyproject.toml
└── src/
    └── shop/
        ├── __init__.py
        ├── domain/
        ├── application/
        ├── infrastructure/
        └── presentation/
```

Здесь `presentation` и `infrastructure` — независимые внешние слои; они могут зависеть от `application` и `domain`. `application` может зависеть от `domain`, а `domain` не должен импортировать внешние слои. Имена пакетов и допустимые зависимости замените своими. Это пример архитектуры, а не требование использовать именно её.

## 1. Import Linter

Проверяет контракты графа импортов. Пакет `shop` должен быть доступен для импорта в окружении, в котором запускается Pyrobocop. Например, для установленного проекта с `src`-layout используйте соответствующее виртуальное окружение и установку целевого пакета.

### Пример INI: `/configs/contracts.ini`

```ini
[importlinter]
root_package = shop
include_external_packages = True
exclude_type_checking_imports = False

[importlinter:contract:dependency-direction]
name = Dependencies must point towards the domain
type = layers
layers =
    shop.presentation | shop.infrastructure
    shop.application
    shop.domain

[importlinter:contract:domain-framework-independence]
name = Domain must not depend on web or persistence frameworks
type = forbidden
source_modules =
    shop.domain
forbidden_modules =
    fastapi
    sqlalchemy
allow_indirect_imports = False
```

Первый контракт запрещает обратные зависимости между слоями и связи между двумя внешними адаптерами. Второй не позволяет домену зависеть от FastAPI или SQLAlchemy, в том числе через промежуточный импорт. Список внешних библиотек адаптируйте к используемому стеку.

### Альтернатива TOML: `pyproject.toml`

Тот же набор контрактов можно описать в TOML и передать путь к этому файлу вместо INI:

```toml
[tool.importlinter]
root_package = "shop"
include_external_packages = true
exclude_type_checking_imports = false

[[tool.importlinter.contracts]]
name = "Dependencies must point towards the domain"
type = "layers"
layers = ["shop.presentation | shop.infrastructure", "shop.application", "shop.domain"]

[[tool.importlinter.contracts]]
name = "Domain must not depend on web or persistence frameworks"
type = "forbidden"
source_modules = ["shop.domain"]
forbidden_modules = ["fastapi", "sqlalchemy"]
allow_indirect_imports = false
```

### Возможные опции

| Опция | Назначение |
| --- | --- |
| `root_package` / `root_packages` | Один или несколько проверяемых пакетов по их Python-именам |
| `include_external_packages` | Включить внешние импорты в граф для контрактов, которым это необходимо |
| `exclude_type_checking_imports` | Не учитывать импорты внутри `if TYPE_CHECKING`; `False` сохраняет их в проверке |
| `type = layers` | Направление зависимостей между слоями (`layers`, `containers`, `exhaustive`, `exhaustive_ignores`) |
| `type = forbidden` | Запрещённые зависимости (`source_modules`, `forbidden_modules`, `allow_indirect_imports`) |
| `type = independence` | Взаимная изоляция пакетов (`modules`) |
| `type = protected` | Ограниченный доступ к модулю (`protected_modules`, `allowed_importers`) |
| `type = private_modules` | Контроль внешних импортов модулей с ведущим подчёркиванием |
| `type = acyclic_siblings` | Запрет циклов между соседними пакетами (`ancestors`, `depth`, `skip_descendants`) |
| `as_packages` | Учитывать дочерние модули для применимых контрактов |
| `ignored_imports` | Точечные исключения из контрактов; в версиях до 2.18 — `ignore_imports` |
| `unmatched_ignored_imports_alerting` | Реакция на неиспользуемое исключение (`error`, `warn`, `none`); в прежних версиях — `unmatched_ignore_imports_alerting` |

В `layers` символ `|` разделяет независимые модули одного уровня, `:` допускает зависимости между ними, а круглые скобки обозначают необязательный слой. `exhaustive` применим только вместе с `containers`. Исключения могут ослаблять контракты; не добавляйте их без обоснования.

Запуск:

```bash
pyrobocop /path/to/project --import-linter \
  --import-linter-config /configs/contracts.ini
```

**Документация:** [форматы и базовые настройки](https://import-linter.readthedocs.io/en/stable/get_started/configure/), [все типы контрактов и общие опции](https://import-linter.readthedocs.io/en/stable/contract_types/), [контракт layers](https://import-linter.readthedocs.io/en/stable/contract_types/layers/).

## 2. Tach

Проверяет разрешённые межмодульные зависимости, интерфейсы и согласование внешних импортов с декларациями зависимостей. В отличие от более абстрактного контракта слоёв Import Linter, здесь можно задать точный список прямых зависимостей каждого модуля.

### Пример TOML: `/configs/tach.toml`

```toml
source_roots = ["src"]
exact = true
forbid_circular_dependencies = true
ignore_type_checking_imports = false
root_module = "forbid"

[[modules]]
path = "shop"
depends_on = []

[[modules]]
path = "shop.domain"
depends_on = []

[[modules]]
path = "shop.application"
depends_on = ["shop.domain"]

[[modules]]
path = "shop.infrastructure"
depends_on = ["shop.application", "shop.domain"]

[[modules]]
path = "shop.presentation"
depends_on = ["shop.application"]
```

В этом примере перечислены предполагаемые реальные прямые зависимости; `exact = true` и `tach check --exact` также сообщат о неиспользуемых декларациях. В этом режиме оставляйте в `depends_on` только действительно необходимые прямые связи. Модуль `shop` учитывает файлы пакета вне четырёх явно выделенных подсистем, например `__init__.py`.

### Возможные опции

| Опция | Назначение |
| --- | --- |
| `source_roots` | Каталоги исходников относительно корня целевого проекта |
| `[[modules]]`, `path` / `paths` | Выделить границы проверяемых модулей или их групп |
| `depends_on` | Перечень разрешённых зависимостей; пустой список запрещает зависимости от других модулей |
| `cannot_depend_on` | Явно запрещённые зависимости, приоритет над `depends_on` |
| `visibility`, `[[interfaces]]`, `expose`, `from` | Ограничить потребителей модуля и разрешённые элементы публичного API |
| `layers`, `layer`, `layers_explicit_depends_on` | Описать уровни архитектуры и при необходимости требовать явных межслойных зависимостей |
| `exact` | Контроль лишних деклараций зависимостей; Pyrobocop уже задаёт `--exact` |
| `forbid_circular_dependencies` | Запрет циклических зависимостей |
| `ignore_type_checking_imports` | Исключать импорты под `TYPE_CHECKING`; при строгой проверке можно оставить `false` |
| `root_module` | Политика кода за пределами объявленных модулей: `ignore`, `allow`, `dependenciesonly`, `forbid` |
| `exclude`, `respect_gitignore` | Исключения из области проверки |
| `[external]`, `exclude`, `rename` | Исключения внешних пакетов и сопоставление имён импорта с именами дистрибутивов |
| `[rules]` | Управление серьёзностью поддерживаемых проверок (`error`, `warn`, `off`), например `unused_external_dependencies`, `unused_ignore_directives` |

Неопределённый `depends_on` означает более разрешительную политику, чем пустой список. `utility`, `unchecked`, исключения и отключение правил также изменяют полноту контроля. Возможности Tach развиваются; сверяйте параметры текущей версии с его документацией.

Pyrobocop не устанавливает `tach.toml` в целевой проект. Он запускает Tach во временной копии дерева с явно переданным конфигом, поэтому `source_roots` относятся к корню целевого проекта, а не к каталогу `/configs`. Git-метаданные не копируются; это важно для режима `respect_gitignore = "if_git_repo"`.

Запуск:

```bash
pyrobocop /path/to/project --tach \
  --tach-config /configs/tach.toml
```

**Документация:** [полный справочник TOML-конфигурации](https://docs.gauge.sh/usage/configuration/), [слои архитектуры](https://docs.gauge.sh/usage/layers/), [команды Tach](https://docs.gauge.sh/usage/commands/).

## 3. Semgrep

Позволяет описывать собственные инженерные правила и подключать наборы готовых правил. Один YAML-файл может содержать несколько независимых проверок.

### Пример YAML: `/configs/rules.yml`

```yaml
rules:
  - id: shop-use-structured-logging
    languages: [python]
    severity: WARNING
    message: Prefer the project logger instead of print().
    pattern: print(...)

  - id: shop-no-dynamic-code-execution
    languages: [python]
    severity: ERROR
    message: Do not execute arbitrary Python expressions or statements.
    pattern-either:
      - pattern: eval(...)
      - pattern: exec(...)

  - id: shop-no-silent-exception
    languages: [python]
    severity: WARNING
    message: Handle or propagate exceptions instead of silently ignoring them.
    pattern-either:
      - pattern: |
          try:
              ...
          except:
              pass
      - pattern: |
          try:
              ...
          except $EXCEPTION:
              pass
```

Правила иллюстрируют три независимые локальные политики: обход принятого логирования, динамическое исполнение кода и молчаливое подавление исключений. Это не полный набор SAST-проверок; возможны как обоснованные исключения, так и пропущенные случаи.

### Возможные опции

| Опция правила | Назначение |
| --- | --- |
| `id`, `message`, `languages`, `severity` | Идентификатор, пояснение, язык и уровень серьёзности |
| `pattern` | Синтаксический шаблон |
| `patterns`, `pattern-either` | Соединение условий по принципу И / ИЛИ |
| `pattern-not`, `pattern-inside`, `pattern-not-inside` | Отрицания и ограничения контекста |
| `pattern-regex`, `pattern-not-regex` | Регулярные выражения, включая отрицательные условия |
| `$NAME`, `...`, `metavariable-regex`, `metavariable-pattern` | Переменные шаблона, произвольные фрагменты и дополнительные условия |
| `mode: taint`, `pattern-sources`, `pattern-sinks`, `pattern-sanitizers`, `pattern-propagators` | Контроль потоков данных от источников до опасных операций |
| `paths.include` / `paths.exclude` | Ограничение правила по путям |
| `metadata` | Дополнительные свойства правила, например классификация или ссылка на внутренний стандарт |
| `fix` | Предлагаемое исправление; Pyrobocop не применяет автоисправления |
| `min-version`, `max-version`, `options` | Совместимость с версией и специальные настройки движка |

В актуальной документации допустимы `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`; совместимые прежние значения — `INFO`, `WARNING`, `ERROR` (использованы в примере). Ограничения `paths` и требования к версии могут сокращать охват. Pyrobocop отмечает неполную проверку, если Semgrep сообщает, что выбранные файлы не были просканированы.

Можно использовать несколько конфигураций, например собственные правила и выбранный набор Registry:

```bash
pyrobocop /path/to/project --semgrep \
  --semgrep-config /configs/rules.yml \
  --semgrep-config p/python
```

Локальный YAML можно предварительно проверить командой `semgrep scan --validate --config /configs/rules.yml`. Добавление `p/python` требует доступа к Semgrep Registry; для полностью локальной работы указывайте только заранее сохранённые локальные правила.

**Документация:** [синтаксис и опции правил](https://docs.semgrep.dev/writing-rules/rule-syntax), [выбор конфигураций и наборов правил](https://docs.semgrep.dev/customize-semgrep-ce), [каталог Registry](https://semgrep.dev/registry).

## 4. CodeQL (необязательно)

В отличие от предыдущих анализаторов пользовательский файл не нужен для запуска CodeQL. Pyrobocop по умолчанию использует `codeql/python-queries:codeql-suites/python-security-and-quality.qls`. Альтернативная suite позволяет выбрать подмножество или собственные запросы.

### Пример query suite: `/configs/python-security.qls`

```yaml
- description: High-confidence Python security checks
- qlpack: codeql/python-queries
- include:
    tags contain: security
    precision:
      - high
      - very-high
```

Пример выбирает из стандартного набора указанного локального query pack только проверки безопасности с высокой точностью. Это намеренное сужение охвата, а не усиление полного профиля; для широкого стандартного аудита не переопределяйте `--codeql-suite`.

### Возможные опции `.qls`

| Инструкция | Назначение |
| --- | --- |
| `description` | Описание назначения набора |
| `query`, `queries` | Добавить отдельный `.ql` или каталог запросов |
| `qlpack`, `version`, `from` | Выбрать query pack, его версию или источник запросов |
| `include`, `exclude` | Фильтры выбора запросов; порядок имеет значение |
| `id`, `kind`, `precision`, `problem.severity`, `security-severity`, `tags contain`, `query path` | Критерии фильтрации по метаданным и путям |
| `import`, `apply` | Переиспользование существующих suite и общих инструкций |

Проверить, какие локальные запросы будут выбраны, можно так:

```bash
codeql resolve queries /configs/python-security.qls
pyrobocop /path/to/project --codeql \
  --codeql-suite /configs/python-security.qls
```

CLI и Python query packs должны быть установлены заранее в соответствии с их лицензией. Pyrobocop не загружает их автоматически.

**Документация:** [создание query suites и все инструкции](https://docs.github.com/en/code-security/tutorials/customize-code-scanning/create-query-suites), [CLI resolve queries](https://docs.github.com/en/code-security/reference/code-scanning/codeql/codeql-cli-manual/resolve-queries), [репозиторий запросов CodeQL](https://github.com/github/codeql).

## 5. Совместный запуск

```bash
pyrobocop /path/to/project --all \
  --import-linter-config /configs/contracts.ini \
  --tach-config /configs/tach.toml \
  --semgrep-config /configs/rules.yml \
  --report-dir quality-reports
```

Передавайте `--codeql-suite` дополнительно, только если нужен специальный набор запросов. Примеры не требуют размещения файлов настроек в репозитории Pyrobocop. Сохраняйте принятые правила проекта под контролем версий и используйте только доверенные конфигурации.
