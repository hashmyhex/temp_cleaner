"""
модуль отчётов: превращает план очистки в понятный текст, csv и строки журнала.

почему отчёт вынесен отдельно от очистки:
так cleaner.py не знает, куда и в каком виде писать результаты, а формат отчёта можно менять независимо.
"""

import csv
import os
from datetime import datetime

# как называть статусы в текстовом отчёте и в консоли
STATUS_LABELS = {
    "planned": "БУДЕТ УДАЛЁН",
    "deleted": "УДАЛЁН",
    "skipped": "ПРОПУЩЕН",
    "error": "ОШИБКА",
}

# как называть статусы в csv: строчными буквами, чтобы таблица читалась спокойнее
CSV_STATUS_LABELS = {
    "planned": "будет удалён",
    "deleted": "удалён",
    "skipped": "пропущен",
    "error": "ошибка",
}

KIND_LABELS = {
    "file": "файл",
    "dir": "каталог",
}


def format_size(size: int) -> str:
    """
    переводит число байт в удобную для человека строку.

    почему не используем стороннюю библиотеку: хватает нескольких условий,
    зато в коде нет лишних зависимостей.
    """
    if size < 1024:
        return f"{size} байт"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} КБ"
    if size < 1024 * 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} МБ"
    return f"{size / (1024 * 1024 * 1024):.2f} ГБ"


def mode_label(plan: dict) -> str:
    """
    возвращает человеческое название режима работы.

    почему режим берём из плана, а не из аргументов: после отмены удаления
    план помнит, что пользователь в итоге ничего не удалил.
    """
    if plan.get("cancelled"):
        return "удаление отменено пользователем, файлы не тронуты"
    if plan["mode"] == "dry-run":
        return "предварительный просмотр, файлы не удаляются"
    return "удаление"


def make_report_paths(
    report_dir: str, moment: datetime | None = None
) -> tuple[str, str]:
    """
    придумывает имена для новых txt и csv отчётов.

    почему добавляем суффикс при совпадении: два запуска в одну секунду не должны затирать отчёты друг друга.
    """
    moment = datetime.now() if moment is None else moment
    base_name = "report_" + moment.strftime("%Y-%m-%d_%H-%M-%S")

    number = 1
    while True:
        suffix = "" if number == 1 else f"_{number}"
        txt_path = os.path.join(report_dir, base_name + suffix + ".txt")
        csv_path = os.path.join(report_dir, base_name + suffix + ".csv")
        if not os.path.exists(txt_path) and not os.path.exists(csv_path):
            return txt_path, csv_path
        number += 1


def summarize(plan: dict, preview: bool = False) -> dict:
    """
    считает итоговые числа для сводки.

    почему считаем по статусам строк, а не отдельным счётчиком при удалении:
    так сводка одинаково работает для предпросмотра, реального удаления и отмены.
    параметр preview нужен для показа плана перед подтверждением, когда удаление ещё не началось.
    """
    candidates = plan["candidates"]
    found_files = [row for row in candidates if row["kind"] == "file"]
    found_dirs = [row for row in candidates if row["kind"] == "dir"]

    planned = [row for row in candidates if row["status"] == "planned"]
    deleted = [row for row in candidates if row["status"] == "deleted"]
    cancelled = plan.get("cancelled", False)

    if cancelled:
        processed = []
    elif plan["mode"] == "dry-run" or preview:
        processed = planned
    else:
        processed = deleted

    processed_files = [row for row in processed if row["kind"] == "file"]
    processed_dirs = [row for row in processed if row["kind"] == "dir"]

    skipped_rows = list(plan["skipped"]) + [
        row for row in candidates if row["status"] == "skipped"
    ]
    error_rows = list(plan["errors"]) + [
        row for row in candidates if row["status"] == "error"
    ]

    return {
        "scanned_files": plan["scanned_files"],
        "found_files": len(found_files),
        "found_dirs": len(found_dirs),
        "found_bytes": sum(row["size"] for row in candidates),
        "processed_files": len(processed_files),
        "processed_dirs": len(processed_dirs),
        "processed_bytes": sum(row["size"] for row in processed),
        "skipped_count": len(skipped_rows),
        "error_count": len(error_rows),
    }


def format_header(plan: dict) -> str:
    """
    собирает короткую шапку для вывода в консоль.

    почему отдельно от полного отчёта: в консоли нужна только суть, а подробности лежат в файлах.
    """
    lines = [
        "очистка временных файлов и каталогов",
        f"режим: {mode_label(plan)}",
        f"целевая папка: {plan['target']}",
    ]
    return "\n".join(lines)


def format_summary(plan: dict, preview: bool = False) -> str:
    """
    собирает текстовую сводку по плану.

    почему показываем найденное и обработанное отдельно: в предпросмотре это одни и те же объекты,
    а при реальном удалении часть файлов может не удалиться из-за ошибки доступа.
    """
    summary = summarize(plan, preview)
    lines = [
        "сводка:",
        f"  просмотрено файлов: {summary['scanned_files']}",
        f"  найдено к удалению: файлов {summary['found_files']}, каталогов {summary['found_dirs']}, объём {format_size(summary['found_bytes'])}",
    ]

    if plan.get("cancelled"):
        lines.append("  удаление отменено пользователем, объекты не тронуты")
    elif plan["mode"] == "dry-run" or preview:
        lines.append(
            "  будет удалено (предпросмотр): "
            f"файлов {summary['processed_files']}, каталогов {summary['processed_dirs']}, объём {format_size(summary['processed_bytes'])}"
        )
    else:
        lines.append(
            "  удалено: "
            f"файлов {summary['processed_files']}, каталогов {summary['processed_dirs']}, объём {format_size(summary['processed_bytes'])}"
        )

    lines.append(f"  пропущено: {summary['skipped_count']}")
    lines.append(f"  ошибок: {summary['error_count']}")
    return "\n".join(lines)


def all_report_rows(plan: dict) -> list[dict]:
    """
    собирает все строки для подробной части отчёта в одном порядке.

    почему сначала кандидаты, потом пропущенные, потом ошибки сканирования:
    так главное видно сверху, а причины и проблемы лежат ниже.
    """
    return list(plan["candidates"]) + list(plan["skipped"]) + list(plan["errors"])


def format_operations(plan: dict) -> str:
    """
    выводит подробный список объектов с их статусами.

    почему у каждой строки есть причина: пользователь должен понимать, почему каталог остался,
    почему файл пропущен или что именно сломалось.
    """
    rows = all_report_rows(plan)
    if not rows:
        return "операции:\n  подходящих объектов не найдено"

    lines = ["операции:"]
    for row in rows:
        status = STATUS_LABELS.get(row["status"], row["status"].upper())
        kind = KIND_LABELS.get(row["kind"], row["kind"])
        line = f"  [{status}] {kind} {format_size(row['size'])}: {row['path']}"
        if row["reason"]:
            if row["status"] in ("skipped", "error"):
                line += f" (причина: {row['reason']})"
            else:
                line += f" ({row['reason']})"
        lines.append(line)
    return "\n".join(lines)


def format_parameters(options: dict) -> list[str]:
    """
    описывает параметры запуска для текстового отчёта.

    почему сохраняем их в отчёте: по файлу должно быть понятно, с какими настройками его получили,
    даже если командная строка уже потерялась.
    """
    categories = (
        ", ".join(options["categories"])
        if options["categories"]
        else "нет, только свои маски"
    )
    patterns = ", ".join(options["patterns"]) if options["patterns"] else "нет"
    exclude = ", ".join(options["exclude"]) if options["exclude"] else "нет"
    older = (
        "без ограничения"
        if options["older_than"] == 0
        else f"старше {options['older_than']} сут."
    )
    min_size = (
        "без ограничения"
        if options["min_size"] == 0
        else f"не меньше {options['min_size'] // 1024} КБ"
    )

    return [
        f"категории: {categories}",
        f"дополнительные маски файлов: {patterns}",
        f"исключения: {exclude}",
        f"возраст: {older}",
        f"минимальный размер: {min_size}",
        f"рекурсивно: {'да' if options['recursive'] else 'нет'}",
        f"удалять каталоги: {'да' if options['remove_dirs'] else 'нет'}",
    ]


def build_text_report(plan: dict) -> str:
    """
    собирает полный текст отчёта для человека.

    почему не печатаем отчёт только в консоль: текстовый файл можно приложить к работе или открыть позже.
    """
    lines = [
        "ОТЧЁТ ОБ ОЧИСТКЕ ВРЕМЕННЫХ ФАЙЛОВ И КАТАЛОГОВ",
        "=" * 52,
        f"дата формирования: {plan['generated_at']}",
        f"режим: {mode_label(plan)}",
        f"целевая папка: {plan['target']}",
        "",
        "ПАРАМЕТРЫ ЗАПУСКА",
    ]
    for line in format_parameters(plan["options"]):
        lines.append("  " + line)

    lines.extend(
        [
            "",
            format_summary(plan).replace("сводка:", "СВОДКА", 1),
            "",
            format_operations(plan).replace("операции:", "ОПЕРАЦИИ", 1),
        ]
    )
    return "\n".join(lines) + "\n"


def write_text_report(plan: dict, path: str) -> None:
    """
    записывает текстовый отчёт в файл.

    почему используем with open: файл закроется сам, даже если при записи случится ошибка.
    """
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        file.write(build_text_report(plan))


def write_csv_report(plan: dict, path: str) -> None:
    """
    записывает подробный список операций в csv.

    почему разделитель точка с запятой и кодировка utf-8-sig: так русский Excel открывает файл
    сразу по колонкам и без кракозябр.
    """
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)

    fieldnames = ["путь", "тип", "размер_байт", "изменён", "статус", "причина"]
    with open(path, "w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames, delimiter=";")
        writer.writeheader()
        for row in all_report_rows(plan):
            writer.writerow(
                {
                    "путь": row["path"],
                    "тип": KIND_LABELS.get(row["kind"], row["kind"]),
                    "размер_байт": row["size"],
                    "изменён": row["modified"],
                    "статус": CSV_STATUS_LABELS.get(row["status"], row["status"]),
                    "причина": row["reason"],
                }
            )


def write_log(log_path: str, message: str) -> None:
    """
    дописывает одну строку в журнал работы утилиты.

    почему журнал пополняется, а не перезаписывается: история запусков помогает разобраться,
    что и когда было удалено.
    """
    folder = os.path.dirname(os.path.abspath(log_path))
    os.makedirs(folder, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(log_path, "a", encoding="utf-8") as file:
        file.write(f"{stamp} | {message}\n")
