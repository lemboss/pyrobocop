"""Загрузка порогов из проекта, переданного командной строке."""

import math
from types import MappingProxyType

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib


DEFAULTS = MappingProxyType({
    "max_function_lines": 20,
    "max_class_methods": 7,
    "max_cyclomatic": 10,
    "max_cognitive": 15,
    "min_maintainability": 20,
    "max_none_count": 0,
    "max_annotation_depth": 2,
    "max_dead_code": 0,
    "min_coverage": 100,
})


def load(path):
    location = (path if path.is_dir() else path.parent) / "pyrobocop.toml"
    try:
        with location.open("rb") as stream:
            document = tomllib.load(stream)
    except FileNotFoundError:
        return dict(DEFAULTS)
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ValueError(f"Не удалось прочитать конфигурацию {location}: {error}") from error
    if set(document) != {"thresholds"} or not isinstance(document["thresholds"], dict):
        raise ValueError(f"Конфигурация {location} должна содержать только раздел thresholds")
    unknown = set(document["thresholds"]) - set(DEFAULTS)
    if unknown:
        raise ValueError(f"Неизвестный порог {sorted(unknown)[0]} в {location}")
    values = dict(DEFAULTS)
    values.update(document["thresholds"])
    validate(values)
    return values


def validate(values):
    for key, value in values.items():
        if key in ("min_maintainability", "min_coverage"):
            valid = (
                not isinstance(value, bool)
                and isinstance(value, (int, float))
                and math.isfinite(value)
                and 0 <= value <= 100
                and (key != "min_coverage" or isinstance(value, int))
            )
            if not valid:
                raise ValueError(f"Порог {key} должен быть числом от 0 до 100")
        elif isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"Порог {key} должен быть неотрицательным целым числом")
