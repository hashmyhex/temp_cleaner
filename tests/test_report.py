"""
тесты модуля report: проверяют сводку, текстовый отчёт, csv и журнал.

почему отчёты проверяются отдельно от очистки: формат файлов важен не меньше самой очистки,
ведь именно по отчёту пользователь понимает, что произошло.
"""

import csv
import os
import tempfile
import time
import unittest
from datetime import datetime

import cleaner
import report
from tests.helpers import make_options, set_age, write_file


class ReportTests(unittest.TestCase):
    """набор тестов для формирования отчётов."""

    def setUp(self) -> None:
        """создаёт временную папку с целью, папкой отчётов и журналом."""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = self.temp_dir.name
        self.target = os.path.join(self.root, "target")
        self.reports = os.path.join(self.root, "reports")
        os.makedirs(self.target)
        os.makedirs(self.reports)
        self.now = time.time()

    def tearDown(self) -> None:
        """удаляет временную папку после теста."""
        self.temp_dir.cleanup()

    def path(self, *parts: str) -> str:
        """собирает путь внутри целевой папки теста."""
        return os.path.join(self.target, *parts)

    def test_make_report_paths_creates_unique_names(self) -> None:
        """проверяет, что имена отчётов содержат дату и не совпадают при повторном запуске."""
        moment = datetime(2026, 12, 15, 10, 30, 0)

        first_txt, first_csv = report.make_report_paths(self.reports, moment)
        self.assertTrue(first_txt.endswith("report_2026-12-15_10-30-00.txt"))
        self.assertTrue(first_csv.endswith("report_2026-12-15_10-30-00.csv"))

        open(first_txt, "w", encoding="utf-8").close()
        open(first_csv, "w", encoding="utf-8").close()

        second_txt, second_csv = report.make_report_paths(self.reports, moment)
        self.assertTrue(second_txt.endswith("report_2026-12-15_10-30-00_2.txt"))
        self.assertTrue(second_csv.endswith("report_2026-12-15_10-30-00_2.csv"))

    def test_summarize_counts_found_planned_and_deleted(self) -> None:
        """проверяет, что сводка правильно считает найденное, пропущенное и удалённое."""
        write_file(self.path("old.tmp"), content="12345", age_days=10, now=self.now)
        write_file(
            self.path("tmp_old", "a.tmp"), content="1234567", age_days=12, now=self.now
        )
        set_age(self.path("tmp_old"), 12, self.now)
        write_file(
            self.path("tmp_keep", "keep.txt"), content="123", age_days=12, now=self.now
        )
        write_file(
            self.path("tmp_keep", "old.tmp"), content="1234", age_days=12, now=self.now
        )
        set_age(self.path("tmp_keep"), 12, self.now)
        write_file(self.path("keep.tmp"), content="12", age_days=10, now=self.now)

        options = make_options(
            self.target, categories=["temp"], exclude=["keep*"], dry_run=False
        )
        plan = cleaner.scan_target(options, now=self.now)

        dry_summary = report.summarize(plan)
        # план ещё не удаляли, поэтому режим удаления покажет ноль обработанных объектов
        self.assertEqual(dry_summary["scanned_files"], 5)
        self.assertEqual(dry_summary["found_files"], 2)
        self.assertEqual(dry_summary["found_dirs"], 1)
        self.assertEqual(dry_summary["found_bytes"], 16)
        self.assertEqual(dry_summary["processed_files"], 0)
        self.assertEqual(dry_summary["skipped_count"], 1)
        self.assertEqual(dry_summary["error_count"], 0)

        cleaner.delete_items(plan)
        done_summary = report.summarize(plan)
        self.assertEqual(done_summary["processed_files"], 2)
        self.assertEqual(done_summary["processed_dirs"], 1)
        self.assertEqual(done_summary["processed_bytes"], 16)

    def test_dry_run_summary_treats_planned_as_would_be_deleted(self) -> None:
        """проверяет, что в предпросмотре найденные файлы считаются теми, что будут удалены."""
        write_file(self.path("old.tmp"), content="12345", age_days=10, now=self.now)
        plan = cleaner.scan_target(
            make_options(self.target, categories=["temp"]), now=self.now
        )

        summary = report.summarize(plan)

        self.assertEqual(summary["found_files"], 1)
        self.assertEqual(summary["processed_files"], 1)
        self.assertEqual(summary["processed_bytes"], 5)

    def test_text_report_contains_header_parameters_summary_and_operations(
        self,
    ) -> None:
        """проверяет, что текстовый отчёт содержит шапку, параметры, сводку и список операций."""
        write_file(self.path("old.tmp"), age_days=10, now=self.now)
        plan = cleaner.scan_target(
            make_options(self.target, categories=["temp"]), now=self.now
        )

        text = report.build_text_report(plan)

        self.assertIn("ОТЧЁТ ОБ ОЧИСТКЕ ВРЕМЕННЫХ ФАЙЛОВ И КАТАЛОГОВ", text)
        self.assertIn("режим: предварительный просмотр", text)
        self.assertIn("категории: temp", text)
        self.assertIn("СВОДКА", text)
        self.assertIn("найдено к удалению: файлов 1, каталогов 0", text)
        self.assertIn("ОПЕРАЦИИ", text)
        self.assertIn("[БУДЕТ УДАЛЁН] файл", text)
        self.assertIn("old.tmp", text)

    def test_text_report_after_delete_and_after_cancel(self) -> None:
        """проверяет, что текстовый отчёт различает реальное удаление и отмену."""
        write_file(self.path("old.tmp"), age_days=10, now=self.now)
        plan = cleaner.scan_target(
            make_options(self.target, categories=["temp"], dry_run=False), now=self.now
        )
        cleaner.delete_items(plan)

        deleted_text = report.build_text_report(plan)
        self.assertIn("режим: удаление", deleted_text)
        self.assertIn("удалено: файлов 1, каталогов 0", deleted_text)
        self.assertIn("[УДАЛЁН] файл", deleted_text)
        self.assertNotIn("[БУДЕТ УДАЛЁН]", deleted_text)

        write_file(self.path("second.tmp"), age_days=10, now=self.now)
        cancel_plan = cleaner.scan_target(
            make_options(self.target, categories=["temp"], dry_run=False), now=self.now
        )
        cancel_plan["cancelled"] = True
        for row in cancel_plan["candidates"]:
            row["status"] = "skipped"
            row["reason"] = "отменено пользователем"

        cancel_text = report.build_text_report(cancel_plan)
        self.assertIn("режим: удаление отменено пользователем", cancel_text)
        self.assertIn("[ПРОПУЩЕН] файл", cancel_text)
        self.assertIn("отменено пользователем", cancel_text)
        self.assertIn("объекты не тронуты", cancel_text)

    def test_csv_report_uses_semicolon_utf8_sig_and_expected_statuses(self) -> None:
        """проверяет csv: разделитель, кодировку с bom и статусы до и после удаления."""
        write_file(self.path("old.tmp"), content="12345", age_days=10, now=self.now)
        plan = cleaner.scan_target(
            make_options(self.target, categories=["temp"]), now=self.now
        )
        planned_csv = os.path.join(self.reports, "planned.csv")

        report.write_csv_report(plan, planned_csv)

        with open(planned_csv, "rb") as file:
            self.assertTrue(file.read(3) == b"\xef\xbb\xbf")

        with open(planned_csv, "r", encoding="utf-8-sig", newline="") as file:
            rows = list(csv.DictReader(file, delimiter=";"))

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["тип"], "файл")
        self.assertEqual(rows[0]["статус"], "будет удалён")
        self.assertEqual(rows[0]["размер_байт"], "5")
        self.assertTrue(rows[0]["путь"].endswith("old.tmp"))

        plan["mode"] = "delete"
        cleaner.delete_items(plan)
        deleted_csv = os.path.join(self.reports, "deleted.csv")
        report.write_csv_report(plan, deleted_csv)

        with open(deleted_csv, "r", encoding="utf-8-sig", newline="") as file:
            deleted_rows = list(csv.DictReader(file, delimiter=";"))

        self.assertEqual(deleted_rows[0]["статус"], "удалён")

    def test_write_text_report_creates_folder_and_file(self) -> None:
        """проверяет, что запись текстового отчёта сама создаёт нужную папку."""
        write_file(self.path("old.tmp"), age_days=10, now=self.now)
        plan = cleaner.scan_target(
            make_options(self.target, categories=["temp"]), now=self.now
        )
        txt_path = os.path.join(self.root, "new_folder", "nested", "report.txt")

        report.write_text_report(plan, txt_path)

        self.assertTrue(os.path.isfile(txt_path))
        with open(txt_path, "r", encoding="utf-8") as file:
            text = file.read()
        self.assertIn("ОТЧЁТ ОБ ОЧИСТКЕ", text)

    def test_write_log_appends_timestamped_lines(self) -> None:
        """проверяет, что журнал дописывает строки с временем и не затирает старые."""
        log_path = os.path.join(self.root, "logs", "nested", "cleaner.log")

        report.write_log(log_path, "первое событие")
        report.write_log(log_path, "второе событие")

        with open(log_path, "r", encoding="utf-8") as file:
            lines = file.read().splitlines()

        self.assertEqual(len(lines), 2)
        self.assertIn(" | первое событие", lines[0])
        self.assertIn(" | второе событие", lines[1])


if __name__ == "__main__":
    unittest.main()
