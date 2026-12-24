"""Локальные сопоставители для проверки без загрузки пакетов из сети."""


def equal_to(expected):
    return lambda actual: (actual == expected, f"Значение {actual!r} не равно {expected!r}")


def assert_that(actual, matcher):
    matched, message = matcher(actual)
    if not matched:
        raise AssertionError(message)
