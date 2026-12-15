"""
создаёт демонстрационную песочницу demo_temp рядом с программой.

зачем это нужно: на защите и в отчёте надо показать очистку на понятных данных,
а не рисковать реальной системной папкой. скрипт всегда пересоздаёт песочницу заново.
"""

import os
import shutil
import time

# папка проекта: demo_temp лежит рядом с main.py, а не зависит от текущей папки запуска
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SANDBOX_DIR = os.path.join(BASE_DIR, "demo_temp")


def write_file(relative_path: str, content: str, age_days: float) -> None:
    """
    создаёт файл в песочнице и выставляет ему нужный возраст.

    почему сразу задаём mtime: иначе все файлы были бы свежими и фильтр --older-than не на чем проверять.
    """
    full_path = os.path.join(SANDBOX_DIR, relative_path)
    folder = os.path.dirname(full_path)
    if folder:
        os.makedirs(folder, exist_ok=True)

    with open(full_path, "w", encoding="utf-8") as file:
        file.write(content)

    stamp = time.time() - age_days * 86400
    os.utime(full_path, (stamp, stamp))


def set_folder_age(relative_path: str, age_days: float) -> None:
    """
    выставляет возраст самой папки.

    почему отдельно от файлов: mtime папки меняется при создании файлов, поэтому его надо ставить последним.
    """
    full_path = os.path.join(SANDBOX_DIR, relative_path)
    stamp = time.time() - age_days * 86400
    os.utime(full_path, (stamp, stamp))


def make_demo() -> None:
    """
    пересоздаёт папку demo_temp со старыми и свежими файлами.

    почему структура именно такая: в ней есть по одному примеру на каждую возможность утилиты,
    включая свежий файл, исключение, вложенную папку и папку со смешанным возрастом.
    """
    if os.path.exists(SANDBOX_DIR):
        shutil.rmtree(SANDBOX_DIR)
    os.makedirs(SANDBOX_DIR)

    # старые временные файлы: они должны попасть в очистку
    write_file("old.tmp", "старый временный файл\n" * 200, 12)
    write_file("big_old.tmp", "a" * (200 * 1024), 12)
    write_file("~$report.docx", "временный файл офиса", 12)

    # старые резервные копии: категория bak
    write_file("backup.bak", "резервная копия", 15)
    write_file("archive.old", "старая версия файла", 15)

    # журнал и кэш: попадут в очистку только если включить категории log и cache
    write_file("app.log", "2026-12-01 10:00:00 ошибка подключения\n" * 50, 10)
    write_file("data.cache", "кэш приложения", 10)

    # свежий временный файл: моложе 7 суток, поэтому по умолчанию не трогается
    write_file("fresh.tmp", "свежий временный файл", 1)

    # файл под исключением keep*: его нельзя удалять в демо-команде с --exclude "keep*"
    write_file("keep.tmp", "этот файл надо сохранить", 12)

    # обычный текстовый файл: под маски не попадает и должен остаться
    write_file("notes.txt", "важные заметки пользователя", 20)

    # вложенная папка: проверяет рекурсивный обход
    write_file("nested/deep/old_nested.tmp", "вложенный старый временный файл", 12)

    # старая временная папка: удаляется целиком, даже если внутри файл без временного расширения
    write_file("tmp_old/inside.txt", "файл внутри временной папки", 12)

    # временная папка с исключённым файлом: целиком не удаляется, но old.tmp внутри чистится
    write_file("tmp_keep/keep.txt", "исключённый файл внутри папки", 12)
    write_file("tmp_keep/old.tmp", "старый файл внутри папки с исключением", 12)

    # папка со старым и свежим файлами: целиком не удаляется, но старый файл внутри чистится
    write_file("temp_mixed/old.tmp", "старый файл в смешанной папке", 12)
    write_file("temp_mixed/new.tmp", "свежий файл в смешанной папке", 1)

    # кэш python: папка категории cache, удалится при --categories cache
    write_file("__pycache__/module.cpython-311.pyc", "условный байт-код", 12)

    # возраст папок ставим после создания всех файлов, иначе mtime сбросится на текущее время
    for folder in (
        "nested/deep",
        "nested",
        "tmp_old",
        "tmp_keep",
        "temp_mixed",
        "__pycache__",
    ):
        set_folder_age(folder, 12)


if __name__ == "__main__":
    make_demo()
    print(f"демо-песочница создана: {SANDBOX_DIR}")
    print(
        "внутри есть старые и свежие файлы, обычные заметки и папки для проверки исключений."
    )
