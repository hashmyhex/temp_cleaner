"""
общие заготовки для тестов: временные файлы с нужным возрастом и типовые параметры очистки.

зачем это нужно: без помощников каждый тест повторял бы создание файлов и расчёт mtime.
"""

import os
import time

import cleaner


def make_options(target: str, **overrides) -> dict:
    """
    собирает словарь параметров для scan_target с разумными значениями по умолчанию.

    почему параметры можно переопределять: так каждый тест меняет только то, что проверяет.
    """
    categories = overrides.pop("categories", ["temp", "bak"])
    patterns = overrides.pop("patterns", [])
    file_masks, dir_masks = cleaner.build_masks(categories, patterns)

    options = {
        "target": target,
        "categories": categories,
        "patterns": patterns,
        "exclude": [],
        "older_than": 7,
        "min_size": 0,
        "recursive": True,
        "remove_dirs": True,
        "dry_run": True,
        "file_masks": file_masks,
        "dir_masks": dir_masks,
        "protected_paths": [],
    }
    options.update(overrides)
    return options


def write_file(
    path: str, content: str = "данные", age_days: float = 10.0, now: float | None = None
) -> None:
    """
    создаёт файл и выставляет ему возраст в сутках.

    почему возраст считается от now: тест и сканирование используют одно и то же время,
    поэтому результат не зависит от того, сколько прошло секунд.
    """
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)

    with open(path, "w", encoding="utf-8") as file:
        file.write(content)

    base = time.time() if now is None else now
    stamp = base - age_days * 86400
    os.utime(path, (stamp, stamp))


def set_age(path: str, age_days: float, now: float | None = None) -> None:
    """
    меняет время изменения у файла или каталога.

    почему отдельная функция: для каталогов возраст надо ставить после создания всех вложенных файлов.
    """
    base = time.time() if now is None else now
    stamp = base - age_days * 86400
    os.utime(path, (stamp, stamp))
