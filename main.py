"""
точка входа утилиты для очистки временных файлов и каталогов.

почему здесь только разбор аргументов и сценарий запуска:
правила поиска лежат в cleaner.py, а формат отчётов в report.py, поэтому этот файл легко читать сверху вниз.
"""

import argparse
import os
import sys
import tempfile
import time
from datetime import datetime

import cleaner
import report

# папка самого проекта: от неё считаем reports и logs, чтобы запуск из другой папки ничего не ломал
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def non_negative_int(value: str) -> int:
    """
    проверяет, что аргумент командной строки это целое неотрицательное число.

    почему не доверяем int() напрямую: пользователь может ввести -1 или слово,
    а понятная ошибка argparse лучше падения с трассировкой.
    """
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("нужно целое число")

    if number < 0:
        raise argparse.ArgumentTypeError("число не может быть отрицательным")
    return number


def split_list(value: str) -> list[str]:
    """
    разбивает строку с параметрами через запятую на список.

    почему убираем пустые куски: запись "temp,,bak" не должна добавлять пустую маску.
    """
    return [part.strip() for part in value.split(",") if part.strip()]


def build_parser() -> argparse.ArgumentParser:
    """
    создаёт парсер аргументов командной строки.

    почему argparse: он сам делает --help, проверяет типы и пишет понятные ошибки,
    а нам не приходится разбирать sys.argv вручную.
    """
    parser = argparse.ArgumentParser(
        prog="temp_cleaner",
        description="утилита для безопасной очистки временных файлов и каталогов.",
        epilog=(
            "пример: python main.py --path demo_temp --categories temp,bak "
            '--older-than 7 --exclude "keep*"'
        ),
    )
    parser.add_argument(
        "--path",
        default=None,
        help="целевая папка, по умолчанию системная временная папка",
    )
    parser.add_argument(
        "--categories",
        default="temp,bak",
        help="категории через запятую: temp, bak, log, cache или none (по умолчанию temp,bak)",
    )
    parser.add_argument(
        "--patterns",
        default="",
        help='дополнительные маски файлов через запятую, например "*.tmp,*.bak"',
    )
    parser.add_argument(
        "--older-than",
        type=non_negative_int,
        default=7,
        metavar="ДНЕЙ",
        help="удалять файлы старше указанного числа суток, 0 отключает проверку (по умолчанию 7)",
    )
    parser.add_argument(
        "--min-size",
        type=non_negative_int,
        default=0,
        metavar="КБ",
        help="минимальный размер файла в килобайтах, 0 отключает проверку (по умолчанию 0)",
    )
    parser.add_argument(
        "--exclude",
        default="",
        help='маски исключений через запятую, например "keep*,important"',
    )
    parser.add_argument(
        "--no-recursive", action="store_true", help="не заходить во вложенные папки"
    )
    parser.add_argument(
        "--no-dirs",
        action="store_true",
        help="не удалять каталоги, чистить только файлы",
    )
    parser.add_argument(
        "--delete",
        action="store_true",
        help="реально удалить найденное, без флага работает предпросмотр",
    )
    parser.add_argument(
        "--yes", action="store_true", help="не спрашивать подтверждение при удалении"
    )
    parser.add_argument(
        "--report-dir",
        default=None,
        help="папка для отчётов, по умолчанию reports рядом с программой",
    )
    return parser


def parse_options(
    args: argparse.Namespace, parser: argparse.ArgumentParser
) -> tuple[list[str], list[str], list[str], list[str], list[str]]:
    """
    разбирает списки категорий, масок и исключений из строковых аргументов.

    почему проверка категорий здесь: argparse не знает про наш словарь категорий,
    поэтому непонятный ввод превращаем в обычную ошибку командной строки.
    """
    categories = [item.lower() for item in split_list(args.categories)]
    if "none" in categories:
        if len(categories) > 1:
            parser.error("none нельзя указывать вместе с другими категориями")
        categories = []

    patterns = split_list(args.patterns)
    try:
        file_masks, dir_masks = cleaner.build_masks(categories, patterns)
    except ValueError as error:
        parser.error(str(error))

    if not file_masks and not dir_masks:
        parser.error(
            "нечего искать: укажи категории или дополнительные маски --patterns"
        )

    exclude = split_list(args.exclude)
    return categories, patterns, exclude, file_masks, dir_masks


def validate_target(target: str) -> str:
    """
    проверяет целевую папку перед сканированием.

    почему возвращаем текст ошибки, а не бросаем исключение:
    так run() может красиво напечатать сообщение и вернуть код 2 без трассировки.
    """
    if not os.path.exists(target):
        return f"папка не найдена: {target}"
    if not os.path.isdir(target):
        return f"это не папка: {target}"
    if not cleaner.is_safe_target(target):
        return "нельзя чистить корень диска, домашнюю или системную папку, а также символьную ссылку"
    return ""


def log_safe(log_path: str, message: str) -> None:
    """
    пишет строку в журнал и не роняет программу, если журнал недоступен.

    почему ошибка журнала не смертельна: очистка и отчёты важнее, а предупреждение пользователь всё равно увидит.
    """
    try:
        report.write_log(log_path, message)
    except OSError as error:
        print(f"предупреждение: не удалось записать журнал: {error}", file=sys.stderr)


def log_plan(log_path: str, prefix: str, plan: dict) -> None:
    """
    записывает в журнал краткие итоги по плану.

    почему одной функцией: одинаковые строки нужны и после сканирования, и после удаления.
    """
    summary = report.summarize(plan)
    log_safe(
        log_path,
        f"{prefix}: файлов найдено {summary['found_files']}, каталогов найдено {summary['found_dirs']}, "
        f"обработано файлов {summary['processed_files']}, каталогов {summary['processed_dirs']}, "
        f"пропущено {summary['skipped_count']}, ошибок {summary['error_count']}",
    )


def run(argv: list[str] | None = None) -> int:
    """
    выполняет полный сценарий: параметры, проверка цели, план, подтверждение, удаление и отчёты.

    почему возвращает код, а не завершает программу сам:
    так тесты могут вызывать run() напрямую и проверять результат без запуска отдельного процесса.
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    categories, patterns, exclude, file_masks, dir_masks = parse_options(args, parser)

    target = os.path.abspath(args.path if args.path else tempfile.gettempdir())
    target_error = validate_target(target)
    if target_error:
        print(f"ошибка: {target_error}", file=sys.stderr)
        return 2

    report_dir = (
        os.path.abspath(args.report_dir)
        if args.report_dir
        else os.path.join(BASE_DIR, "reports")
    )
    log_file = os.path.join(BASE_DIR, "logs", "cleaner.log")

    # папку отчётов создаём до сканирования: если сюда нельзя писать, лучше узнать об этом до удаления
    try:
        os.makedirs(report_dir, exist_ok=True)
    except OSError as error:
        print(
            f"ошибка: не удалось создать папку отчётов {report_dir}: {error}",
            file=sys.stderr,
        )
        return 2
    if not os.path.isdir(report_dir):
        print(
            f"ошибка: путь для отчётов не является папкой: {report_dir}",
            file=sys.stderr,
        )
        return 2

    moment = time.time()
    txt_path, csv_path = report.make_report_paths(
        report_dir, datetime.fromtimestamp(moment)
    )

    options = {
        "target": target,
        "categories": categories,
        "patterns": patterns,
        "exclude": exclude,
        "older_than": args.older_than,
        "min_size": args.min_size * 1024,
        "recursive": not args.no_recursive,
        "remove_dirs": not args.no_dirs,
        "dry_run": not args.delete,
        "file_masks": file_masks,
        "dir_masks": dir_masks,
        # эти пути нельзя удалять и обходить: сюда попадут текущие отчёты, журнал и папка отчётов
        "protected_paths": [txt_path, csv_path, log_file, report_dir],
    }

    mode_text = "предпросмотр" if not args.delete else "удаление"
    log_safe(
        log_file,
        f"старт: режим={mode_text}, цель={target}, категории={','.join(categories) or 'нет'}",
    )

    plan = cleaner.scan_target(options, now=moment)
    print(report.format_header(plan))
    print()
    # до подтверждения показываем план как предпросмотр, даже если запущен режим удаления
    print(report.format_summary(plan, preview=True))

    exit_code = 0
    if plan["errors"]:
        exit_code = 1
    log_plan(log_file, "сканирование завершено", plan)

    if not args.delete:
        # предпросмотр: ничего не удаляем, только показываем список
        print()
        print(report.format_operations(plan))
        log_safe(log_file, "предпросмотр завершён, файлы не изменялись")
    else:
        confirmed = args.yes
        if not confirmed:
            print()
            print(report.format_operations(plan))
            print()
            print(
                "для подтверждения удаления введи YES, любой другой ответ отменит операцию"
            )
            try:
                answer = input("подтвердить удаление? ").strip().upper()
            except (EOFError, KeyboardInterrupt):
                answer = ""
            confirmed = answer == "YES"

        if not confirmed:
            # отмена это не ошибка: помечаем кандидатов пропущенными, чтобы отчёт честно показал причину
            plan["cancelled"] = True
            for item in plan["candidates"]:
                if item["status"] == "planned":
                    item["status"] = "skipped"
                    item["reason"] = "отменено пользователем"
            print()
            print(report.format_summary(plan))
            log_safe(log_file, "удаление отменено пользователем")
        else:
            cleaner.delete_items(plan)
            print()
            print(report.format_summary(plan))
            print()
            print(report.format_operations(plan))
            log_plan(log_file, "удаление завершено", plan)

    if any(item["status"] == "error" for item in plan["candidates"]):
        exit_code = 1

    # отчёт пишем всегда, даже при отмене или нуле найденных объектов: так видно, что запуск был
    try:
        report.write_text_report(plan, txt_path)
        report.write_csv_report(plan, csv_path)
    except OSError as error:
        print(f"ошибка: не удалось записать отчёт: {error}", file=sys.stderr)
        exit_code = 1
        log_safe(log_file, f"ошибка записи отчёта: {error}")
    else:
        print()
        print(f"текстовый отчёт: {txt_path}")
        print(f"csv-отчёт: {csv_path}")
        log_safe(log_file, f"отчёты сохранены: {txt_path}; {csv_path}")

    print(f"журнал: {log_file}")
    log_safe(log_file, f"завершение работы, код возврата {exit_code}")
    return exit_code


if __name__ == "__main__":
    sys.exit(run())
