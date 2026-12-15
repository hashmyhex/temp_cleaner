"""
тесты командной строки: проверяют полный сценарий запуска main.run без отдельного процесса.

почему вызываем run() напрямую: так тесты быстрее, а вывод и код возврата удобно проверять через StringIO.
"""

import contextlib
import io
import os
import tempfile
import unittest
from unittest.mock import patch

import main
from tests.helpers import write_file


class CliTests(unittest.TestCase):
    """набор тестов для сценариев командной строки."""

    def setUp(self) -> None:
        """создаёт временную папку с целью и папкой для отчётов."""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = self.temp_dir.name
        self.target = os.path.join(self.root, "target")
        self.reports = os.path.join(self.root, "reports")
        os.makedirs(self.target)

    def tearDown(self) -> None:
        """удаляет временную папку после теста."""
        self.temp_dir.cleanup()

    def path(self, *parts: str) -> str:
        """собирает путь внутри целевой папки теста."""
        return os.path.join(self.target, *parts)

    def run_main(self, arguments: list[str]) -> tuple[int, str, str]:
        """запускает main.run и перехватывает stdout и stderr."""
        output = io.StringIO()
        errors = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            code = main.run(arguments)
        return code, output.getvalue(), errors.getvalue()

    def report_files(self) -> tuple[str, str]:
        """находит созданные txt и csv отчёты в папке отчётов."""
        names = sorted(os.listdir(self.reports))
        txt_files = [name for name in names if name.endswith(".txt")]
        csv_files = [name for name in names if name.endswith(".csv")]
        self.assertEqual(len(txt_files), 1)
        self.assertEqual(len(csv_files), 1)
        return os.path.join(self.reports, txt_files[0]), os.path.join(
            self.reports, csv_files[0]
        )

    def test_dry_run_keeps_files_and_creates_reports(self) -> None:
        """проверяет, что запуск без --delete оставляет файлы на месте и создаёт оба отчёта."""
        write_file(self.path("old.tmp"), age_days=10)
        write_file(self.path("notes.txt"), age_days=10)

        code, output, _ = self.run_main(
            ["--path", self.target, "--older-than", "0", "--report-dir", self.reports]
        )

        self.assertEqual(code, 0)
        self.assertTrue(os.path.exists(self.path("old.tmp")))
        self.assertIn("предварительный просмотр", output)
        self.assertIn("[БУДЕТ УДАЛЁН]", output)

        txt_path, _ = self.report_files()
        with open(txt_path, "r", encoding="utf-8") as file:
            text = file.read()
        self.assertIn("БУДЕТ УДАЛЁН", text)
        self.assertIn("old.tmp", text)
        self.assertNotIn("notes.txt", text)

    def test_delete_with_yes_removes_matching_and_keeps_other(self) -> None:
        """проверяет, что с --delete --yes подходящий файл удаляется, а обычный остаётся."""
        write_file(self.path("old.tmp"), age_days=10)
        write_file(self.path("notes.txt"), age_days=10)

        code, output, _ = self.run_main(
            [
                "--path",
                self.target,
                "--older-than",
                "0",
                "--delete",
                "--yes",
                "--report-dir",
                self.reports,
            ]
        )

        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(self.path("old.tmp")))
        self.assertTrue(os.path.exists(self.path("notes.txt")))
        self.assertIn("[УДАЛЁН]", output)

        txt_path, csv_path = self.report_files()
        with open(txt_path, "r", encoding="utf-8") as file:
            text = file.read()
        self.assertIn("режим: удаление", text)
        self.assertIn("[УДАЛЁН] файл", text)
        self.assertNotIn("[БУДЕТ УДАЛЁН]", text)
        with open(csv_path, "r", encoding="utf-8-sig") as file:
            csv_text = file.read()
        self.assertIn(";удалён;", csv_text)

    def test_delete_cancel_keeps_files_and_marks_report(self) -> None:
        """проверяет, что отказ на запросе подтверждения оставляет файлы и попадает в отчёт."""
        write_file(self.path("old.tmp"), age_days=10)

        with patch("builtins.input", return_value="no"):
            code, output, _ = self.run_main(
                [
                    "--path",
                    self.target,
                    "--older-than",
                    "0",
                    "--delete",
                    "--report-dir",
                    self.reports,
                ]
            )

        self.assertEqual(code, 0)
        self.assertTrue(os.path.exists(self.path("old.tmp")))
        self.assertIn("отменено пользователем", output)

        txt_path, _ = self.report_files()
        with open(txt_path, "r", encoding="utf-8") as file:
            text = file.read()
        self.assertIn("режим: удаление отменено пользователем", text)
        self.assertIn("[ПРОПУЩЕН] файл", text)
        self.assertIn("отменено пользователем", text)

    def test_delete_confirmation_yes_removes_file(self) -> None:
        """проверяет, что ввод YES подтверждает удаление без флага --yes."""
        write_file(self.path("old.tmp"), age_days=10)

        with patch("builtins.input", return_value="YES"):
            code, _, _ = self.run_main(
                [
                    "--path",
                    self.target,
                    "--older-than",
                    "0",
                    "--delete",
                    "--report-dir",
                    self.reports,
                ]
            )

        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(self.path("old.tmp")))

    def test_delete_error_sets_exit_code_one_and_writes_error_to_report(self) -> None:
        """проверяет, что ошибка удаления даёт код 1 и попадает в отчёт как ошибка."""
        write_file(self.path("old.tmp"), age_days=10)

        with patch(
            "cleaner.os.remove", side_effect=PermissionError(13, "доступ запрещён")
        ):
            code, output, _ = self.run_main(
                [
                    "--path",
                    self.target,
                    "--older-than",
                    "0",
                    "--delete",
                    "--yes",
                    "--report-dir",
                    self.reports,
                ]
            )

        self.assertEqual(code, 1)
        self.assertTrue(os.path.exists(self.path("old.tmp")))
        self.assertIn("[ОШИБКА]", output)

        txt_path, _ = self.report_files()
        with open(txt_path, "r", encoding="utf-8") as file:
            text = file.read()
        self.assertIn("[ОШИБКА] файл", text)
        self.assertIn("ошибок: 1", text)

    def test_missing_target_returns_code_two_and_no_reports(self) -> None:
        """проверяет, что несуществующая цель даёт код 2 и не создаёт отчёты."""
        missing = os.path.join(self.root, "does_not_exist")

        code, _, errors = self.run_main(
            ["--path", missing, "--report-dir", self.reports]
        )

        self.assertEqual(code, 2)
        self.assertIn("не найдена", errors)
        self.assertFalse(os.path.exists(self.reports))

    def test_unsafe_root_target_returns_code_two(self) -> None:
        """проверяет, что корень диска нельзя выбрать целью очистки."""
        code, _, errors = self.run_main(
            ["--path", os.path.abspath(os.sep), "--report-dir", self.reports]
        )

        self.assertEqual(code, 2)
        self.assertIn("нельзя чистить", errors)

    def test_invalid_category_and_negative_age_exit_with_code_two(self) -> None:
        """проверяет, что неверная категория и отрицательный возраст отклоняются argparse с кодом 2."""
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            with self.assertRaises(SystemExit) as category_exit:
                main.run(
                    [
                        "--path",
                        self.target,
                        "--categories",
                        "unknown",
                        "--report-dir",
                        self.reports,
                    ]
                )
        self.assertEqual(category_exit.exception.code, 2)

        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as age_exit:
                main.run(
                    [
                        "--path",
                        self.target,
                        "--older-than",
                        "-1",
                        "--report-dir",
                        self.reports,
                    ]
                )
        self.assertEqual(age_exit.exception.code, 2)

    def test_custom_patterns_no_recursive_and_no_dirs(self) -> None:
        """проверяет совместную работу своих масок, --no-recursive и --no-dirs."""
        write_file(self.path("top.custom"), age_days=10)
        write_file(self.path("nested", "deep.custom"), age_days=10)
        write_file(self.path("data.tmp"), age_days=10)

        code, _, _ = self.run_main(
            [
                "--path",
                self.target,
                "--categories",
                "none",
                "--patterns",
                "*.custom",
                "--older-than",
                "0",
                "--no-recursive",
                "--no-dirs",
                "--report-dir",
                self.reports,
            ]
        )

        self.assertEqual(code, 0)
        txt_path, _ = self.report_files()
        with open(txt_path, "r", encoding="utf-8") as file:
            text = file.read()
        self.assertIn("top.custom", text)
        self.assertNotIn("deep.custom", text)
        self.assertNotIn("data.tmp", text)
        self.assertIn("категории: нет, только свои маски", text)
        self.assertIn("рекурсивно: нет", text)
        self.assertIn("удалять каталоги: нет", text)

    def test_min_size_is_passed_to_cleaner_in_kilobytes(self) -> None:
        """проверяет, что --min-size в килобайтах действительно отсекает маленький файл."""
        write_file(self.path("small.tmp"), content="x" * 100, age_days=10)
        write_file(self.path("big.tmp"), content="x" * 3000, age_days=10)

        code, output, _ = self.run_main(
            [
                "--path",
                self.target,
                "--older-than",
                "0",
                "--min-size",
                "1",
                "--report-dir",
                self.reports,
            ]
        )

        self.assertEqual(code, 0)
        self.assertIn("big.tmp", output)
        self.assertNotIn("small.tmp", output)


if __name__ == "__main__":
    unittest.main()
