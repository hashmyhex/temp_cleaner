"""
модуль очистки: здесь собраны правила, по которым утилита ищет временные файлы и каталоги.

почему логика вынесена отдельно от main.py:
так её можно тестировать без запуска командной строки, а main.py занимается только общением с пользователем.
"""

import fnmatch
import os
import shutil
import time
from datetime import datetime

# маски файлов для каждой категории: пользователь выбирает категории, а не пишет маски вручную
CATEGORY_PATTERNS = {
    "temp": ["*.tmp", "*.temp", "~$*"],
    "bak": ["*.bak", "*.old"],
    "log": ["*.log"],
    "cache": ["*.cache"],
}

# маски каталогов: они осторожнее файловых, чтобы случайно не задеть например папку templates
DIRECTORY_PATTERNS = {
    "temp": ["tmp", "temp", "tmp_*", "temp_*"],
    "cache": [".cache", "cache", "__pycache__"],
    "bak": [],
    "log": [],
}


def build_masks(
    categories: list[str], extra_patterns: list[str]
) -> tuple[list[str], list[str]]:
    """
    собирает маски файлов и каталогов из выбранных категорий и дополнительных масок.

    почему возвращаем два списка: файлы и каталоги проверяются по разным правилам,
    поэтому смешивать их в один список неудобно.
    """
    file_masks = []
    dir_masks = []

    for category in categories:
        if category not in CATEGORY_PATTERNS:
            raise ValueError(f"неизвестная категория: {category}")
        file_masks.extend(CATEGORY_PATTERNS[category])
        dir_masks.extend(DIRECTORY_PATTERNS[category])

    # свои маски добавляем только к файлам: для каталогов они слишком опасны
    file_masks.extend(extra_patterns)
    return file_masks, dir_masks


def get_protected_paths() -> list[str]:
    """
    возвращает пути, которые нельзя выбирать целью очистки.

    почему проверяем именно эти пути: корень диска, домашний каталог и системные папки
    слишком легко повредить, а временные файлы обычно лежат глубже.
    """
    paths = []
    home = os.path.expanduser("~")
    if home:
        paths.append(home)

    for variable in ("WINDIR", "ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
        value = os.environ.get(variable)
        if value:
            paths.append(value)
    return paths


def is_same_or_parent(path: str, other: str) -> bool:
    """
    проверяет, совпадает ли path с other или является его родительской папкой.

    почему без os.path.commonpath: он бросает ошибку для путей на разных дисках,
    а простое сравнение строк работает предсказуемо.
    """
    first = os.path.normcase(os.path.abspath(path))
    second = os.path.normcase(os.path.abspath(other))

    if first == second:
        return True

    # добавляем разделитель, чтобы папка users не считалась родителем папки users2
    if not first.endswith(os.sep):
        first = first + os.sep
    return second.startswith(first)


def is_safe_target(path: str) -> bool:
    """
    проверяет, можно ли чистить указанную папку.

    почему запрещаем не только сами защищённые папки, но и их родителей:
    иначе можно выбрать общую папку пользователей и задеть домашние каталоги.
    """
    full_path = os.path.abspath(path)

    # корень диска нельзя чистить никогда
    if os.path.dirname(full_path) == full_path:
        return False

    # саму ссылку не трогаем: за ней может скрываться совсем другая папка
    if os.path.islink(full_path):
        return False

    for protected in get_protected_paths():
        if is_same_or_parent(full_path, protected):
            return False
    return True


def matches_any(name: str, masks: list[str]) -> bool:
    """
    проверяет, подходит ли имя хотя бы под одну маску.

    почему приводим к нижнему регистру: на Windows имена файлов не различают регистр,
    и правило должно работать одинаково на любой системе.
    """
    lower_name = name.lower()
    for mask in masks:
        if fnmatch.fnmatch(lower_name, mask.lower()):
            return True
    return False


def is_excluded(relative_path: str, name: str, exclude_masks: list[str]) -> bool:
    """
    проверяет, попало ли имя или относительный путь под исключение.

    почему смотрим и имя, и путь: маска keep* должна защищать файл в любой папке,
    а маска sub/keep* только конкретное место.
    """
    normalized = relative_path.replace("\\", "/")
    for mask in exclude_masks:
        # маску тоже приводим к прямым слешам, чтобы sub\keep* и sub/keep* работали одинаково
        lower_mask = mask.replace("\\", "/").lower()
        if fnmatch.fnmatch(name.lower(), lower_mask):
            return True
        if fnmatch.fnmatch(normalized.lower(), lower_mask):
            return True
    return False


def path_key(path: str) -> str:
    """
    делает ключ для сравнения путей без учёта регистра.

    почему не сравниваем строки напрямую: один и тот же файл можно записать
    с разным регистром букв и разными разделителями.
    """
    return os.path.normcase(os.path.abspath(path))


def format_time(timestamp: float) -> str:
    """
    переводит время из секунд в понятную строку для отчёта.

    почему формат без часового пояса: отчёт читает человек на этом же компьютере,
    поэтому локальное время ему понятнее.
    """
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")


def make_row(
    path: str,
    relative: str,
    kind: str,
    size: int,
    timestamp: float,
    status: str,
    reason: str = "",
) -> dict:
    """
    создаёт одну строку для плана или отчёта.

    почему строки это словари: их удобно передавать в report.py и записывать в csv без отдельных классов.
    """
    return {
        "path": path,
        # относительный путь всегда с прямыми слешами, чтобы отчёт выглядел одинаково на windows и linux
        "relative": relative.replace("\\", "/"),
        "kind": kind,
        "size": size,
        "modified": format_time(timestamp),
        "status": status,
        "reason": reason,
    }


def inspect_directory(
    directory: str, target: str, exclude_masks: list[str], protected_keys: list[str]
) -> dict:
    """
    смотрит, что лежит внутри каталога, прежде чем удалять его целиком.

    почему это нужно: каталог можно удалить только если внутри нет исключённых или служебных файлов
    и если всё его содержимое старше порога возраста.
    """
    result = {
        "blocked": "",
        "blocked_reason": "",
        "size": 0,
        "file_count": 0,
        "newest_mtime": os.path.getmtime(directory),
    }

    def on_error(error: OSError) -> None:
        # ошибку доступа запоминаем как причину не трогать весь каталог
        result["blocked"] = getattr(error, "filename", directory) or directory
        result["blocked_reason"] = f"нет доступа: {error.strerror or error}"

    for current, dirnames, filenames in os.walk(
        directory, topdown=True, onerror=on_error, followlinks=False
    ):
        if result["blocked"]:
            return result

        # проверяем вложенные папки: исключённую или ссылку не обходим
        for dirname in list(dirnames):
            full_path = os.path.join(current, dirname)
            relative = os.path.relpath(full_path, target)
            if os.path.islink(full_path):
                result["blocked"] = relative
                result["blocked_reason"] = "внутри есть символьная ссылка"
                return result
            if path_key(full_path) in protected_keys:
                result["blocked"] = relative
                result["blocked_reason"] = (
                    "внутри есть служебный файл отчёта или журнала"
                )
                return result
            if is_excluded(relative, dirname, exclude_masks):
                result["blocked"] = relative
                result["blocked_reason"] = "внутри есть исключённый путь"
                return result

            # возраст вложенной папки тоже важен: свежая пустая папка не должна удаляться вместе с родителем
            try:
                dir_stat = os.stat(full_path)
            except OSError as error:
                result["blocked"] = relative
                result["blocked_reason"] = f"нет доступа: {error.strerror or error}"
                return result
            if dir_stat.st_mtime > result["newest_mtime"]:
                result["newest_mtime"] = dir_stat.st_mtime

        for filename in filenames:
            full_path = os.path.join(current, filename)
            relative = os.path.relpath(full_path, target)

            if os.path.islink(full_path):
                result["blocked"] = relative
                result["blocked_reason"] = "внутри есть символьная ссылка"
                return result
            if path_key(full_path) in protected_keys:
                result["blocked"] = relative
                result["blocked_reason"] = (
                    "внутри есть служебный файл отчёта или журнала"
                )
                return result
            if is_excluded(relative, filename, exclude_masks):
                result["blocked"] = relative
                result["blocked_reason"] = "внутри есть исключённый путь"
                return result

            try:
                stat = os.stat(full_path)
            except OSError as error:
                result["blocked"] = relative
                result["blocked_reason"] = f"нет доступа: {error.strerror or error}"
                return result

            result["size"] += stat.st_size
            result["file_count"] += 1
            if stat.st_mtime > result["newest_mtime"]:
                result["newest_mtime"] = stat.st_mtime

    return result


def scan_target(options: dict, now: float | None = None) -> dict:
    """
    проходит по целевой папке и составляет план: что можно удалить, а что пропускаем.

    почему сначала план, а не удаление: так работают предпросмотр, подтверждение и отчёт,
    а пользователь видит последствия до того, как что-то пропадёт с диска.
    """
    target = os.path.abspath(options["target"])
    current_time = time.time() if now is None else now
    cutoff = current_time - options["older_than"] * 86400
    protected_keys = [path_key(path) for path in options.get("protected_paths", [])]

    plan = {
        "target": target,
        "generated_at": format_time(current_time),
        "mode": "dry-run" if options["dry_run"] else "delete",
        "cancelled": False,
        "options": options,
        "scanned_files": 0,
        "candidates": [],
        "skipped": [],
        "errors": [],
    }

    def add_skipped(
        full_path: str,
        kind: str,
        reason: str,
        size: int = 0,
        timestamp: float | None = None,
    ) -> None:
        # пропущенные объекты тоже попадают в отчёт, чтобы было понятно, почему файл остался
        relative = os.path.relpath(full_path, target)
        actual_time = timestamp
        if actual_time is None:
            try:
                # lstat не идёт по ссылке, поэтому безопасен даже для битой ссылки
                actual_time = os.lstat(full_path).st_mtime
            except OSError:
                actual_time = current_time
        plan["skipped"].append(
            make_row(full_path, relative, kind, size, actual_time, "skipped", reason)
        )

    def on_walk_error(error: OSError) -> None:
        # если папку не удалось прочитать, не роняем программу, а записываем ошибку в план
        failed_path = getattr(error, "filename", target) or target
        relative = os.path.relpath(failed_path, target)
        plan["errors"].append(
            make_row(
                failed_path,
                relative,
                "dir",
                0,
                current_time,
                "error",
                f"нет доступа: {error.strerror or error}",
            )
        )

    root_key = path_key(target)

    for current, dirnames, filenames in os.walk(
        target, topdown=True, onerror=on_walk_error, followlinks=False
    ):
        current_key = path_key(current)

        # сначала разбираемся с вложенными папками, потому что от этого зависит, надо ли в них заходить
        kept_dirs = []
        for dirname in dirnames:
            full_path = os.path.join(current, dirname)
            relative = os.path.relpath(full_path, target)

            if os.path.islink(full_path):
                add_skipped(full_path, "dir", "символьная ссылка")
                continue

            if is_excluded(relative, dirname, options["exclude"]):
                # исключённую папку не обходим совсем, иначе исключение потеряло бы смысл
                continue

            if path_key(full_path) in protected_keys:
                # папку с отчётами или журналом не удаляем и внутрь не заходим
                add_skipped(full_path, "dir", "служебная папка отчётов или журнала")
                continue

            dir_is_candidate = options["remove_dirs"] and matches_any(
                dirname, options["dir_masks"]
            )
            if dir_is_candidate:
                info = inspect_directory(
                    full_path, target, options["exclude"], protected_keys
                )
                if info["blocked"]:
                    # папку не удаляем целиком, но внутрь заходим: вдруг там есть подходящие файлы
                    add_skipped(
                        full_path,
                        "dir",
                        f"каталог не удалён: {info['blocked_reason']} ({info['blocked']})",
                    )
                    kept_dirs.append(dirname)
                    continue

                if options["older_than"] > 0 and info["newest_mtime"] >= cutoff:
                    add_skipped(
                        full_path, "dir", "каталог содержит файлы новее порога возраста"
                    )
                    kept_dirs.append(dirname)
                    continue

                # каталог подходит целиком: добавляем его в план и не заходим внутрь отдельно
                plan["scanned_files"] += info["file_count"]
                row = make_row(
                    full_path,
                    relative,
                    "dir",
                    info["size"],
                    info["newest_mtime"],
                    "planned",
                )
                row["reason"] = f"внутри файлов: {info['file_count']}"
                plan["candidates"].append(row)
                continue

            kept_dirs.append(dirname)

        # в нерекурсивном режиме в корневой папке дальше верхнего уровня не идём
        if options["recursive"] or current_key != root_key:
            dirnames[:] = kept_dirs
        else:
            dirnames[:] = []

        for filename in filenames:
            full_path = os.path.join(current, filename)
            relative = os.path.relpath(full_path, target)
            plan["scanned_files"] += 1

            try:
                stat = os.stat(full_path, follow_symlinks=False)
                modified = stat.st_mtime
                size = stat.st_size
            except OSError as error:
                plan["errors"].append(
                    make_row(
                        full_path,
                        relative,
                        "file",
                        0,
                        current_time,
                        "error",
                        f"нет доступа: {error.strerror or error}",
                    )
                )
                continue

            if os.path.islink(full_path):
                add_skipped(full_path, "file", "символьная ссылка", size, modified)
                continue

            if path_key(full_path) in protected_keys:
                add_skipped(
                    full_path,
                    "file",
                    "служебный файл отчёта или журнала",
                    size,
                    modified,
                )
                continue

            if is_excluded(relative, filename, options["exclude"]):
                continue

            if not matches_any(filename, options["file_masks"]):
                continue

            if options["older_than"] > 0 and modified >= cutoff:
                continue

            if size < options["min_size"]:
                continue

            plan["candidates"].append(
                make_row(full_path, relative, "file", size, modified, "planned")
            )

    return plan


def delete_items(plan: dict) -> dict:
    """
    удаляет объекты из готового плана и помечает результат каждого шага.

    почему ошибка одного файла не останавливает всю очистку: заблокированный файл не должен мешать
    удалить остальные, а причина ошибки попадёт в отчёт.
    """
    for item in plan["candidates"]:
        if item["status"] != "planned":
            continue

        try:
            if item["kind"] == "file":
                os.remove(item["path"])
            else:
                shutil.rmtree(item["path"])
            item["status"] = "deleted"
        except OSError as error:
            item["status"] = "error"
            item["reason"] = f"не удалось удалить: {error.strerror or error}"

    return plan
