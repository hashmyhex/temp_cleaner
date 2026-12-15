"""
тесты модуля cleaner: проверяют поиск, фильтры, исключения, каталоги и удаление.

почему тесты работают только во временной папке: настоящие временные файлы пользователя трогать нельзя.
"""

import os
import tempfile
import time
import unittest
from unittest.mock import patch

import cleaner
from tests.helpers import make_options, set_age, write_file


class CleanerTests(unittest.TestCase):
    """набор тестов для правил очистки."""

    def setUp(self) -> None:
        """создаёт отдельную временную папку для каждого теста."""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.target = self.temp_dir.name
        self.now = time.time()

    def tearDown(self) -> None:
        """удаляет временную папку после теста, даже если тест упал."""
        self.temp_dir.cleanup()

    def path(self, *parts: str) -> str:
        """собирает путь внутри временной папки теста."""
        return os.path.join(self.target, *parts)

    def relative_names(self, plan: dict) -> list[str]:
        """возвращает отсортированные относительные пути кандидатов для удобного сравнения."""
        return sorted(row["relative"] for row in plan["candidates"])

    def test_build_masks_adds_categories_and_extra_patterns(self) -> None:
        """проверяет, что категории и свои маски собираются в отдельные списки файлов и каталогов."""
        file_masks, dir_masks = cleaner.build_masks(["temp", "bak"], ["*.log"])

        self.assertIn("*.tmp", file_masks)
        self.assertIn("*.old", file_masks)
        self.assertIn("*.log", file_masks)
        self.assertIn("tmp_*", dir_masks)
        self.assertNotIn("cache", dir_masks)

        with self.assertRaises(ValueError):
            cleaner.build_masks(["unknown"], [])

    def test_safe_target_rejects_root_home_and_accepts_temp(self) -> None:
        """проверяет, что корень диска и домашняя папка запрещены, а временная папка разрешена."""
        root = os.path.abspath(os.sep)
        home = os.path.expanduser("~")

        self.assertFalse(cleaner.is_safe_target(root))
        self.assertFalse(cleaner.is_safe_target(home))
        self.assertTrue(cleaner.is_safe_target(self.target))

    def test_dry_run_finds_only_matching_old_files(self) -> None:
        """проверяет, что в предпросмотре находятся только старые файлы нужных категорий."""
        write_file(self.path("old.tmp"), age_days=10, now=self.now)
        write_file(self.path("old.bak"), age_days=10, now=self.now)
        write_file(self.path("fresh.tmp"), age_days=1, now=self.now)
        write_file(self.path("notes.txt"), age_days=10, now=self.now)
        write_file(self.path("nested", "deep.tmp"), age_days=10, now=self.now)

        plan = cleaner.scan_target(
            make_options(self.target, categories=["temp", "bak"]), now=self.now
        )

        self.assertEqual(
            self.relative_names(plan), ["nested/deep.tmp", "old.bak", "old.tmp"]
        )
        self.assertTrue(all(row["status"] == "planned" for row in plan["candidates"]))
        self.assertTrue(os.path.exists(self.path("old.tmp")))
        self.assertTrue(os.path.exists(self.path("fresh.tmp")))
        self.assertEqual(plan["mode"], "dry-run")

    def test_age_zero_disables_age_filter(self) -> None:
        """проверяет, что при --older-than 0 свежий файл тоже становится кандидатом."""
        write_file(self.path("fresh.tmp"), age_days=0.5, now=self.now)

        plan = cleaner.scan_target(
            make_options(self.target, categories=["temp"], older_than=0), now=self.now
        )

        self.assertEqual(self.relative_names(plan), ["fresh.tmp"])

    def test_min_size_filters_files(self) -> None:
        """проверяет, что минимальный размер отсекает слишком маленькие файлы."""
        write_file(self.path("small.tmp"), content="x" * 100, age_days=10, now=self.now)
        write_file(self.path("big.tmp"), content="x" * 3000, age_days=10, now=self.now)

        plan = cleaner.scan_target(
            make_options(self.target, categories=["temp"], min_size=1024), now=self.now
        )

        self.assertEqual(self.relative_names(plan), ["big.tmp"])

    def test_exclude_skips_file_and_directory(self) -> None:
        """проверяет, что маска исключения защищает и файл, и целую папку."""
        write_file(self.path("old.tmp"), age_days=10, now=self.now)
        write_file(self.path("keep.tmp"), age_days=10, now=self.now)
        write_file(self.path("tmp_skip", "old.tmp"), age_days=12, now=self.now)
        set_age(self.path("tmp_skip"), 12, self.now)

        options = make_options(
            self.target, categories=["temp"], exclude=["keep*", "tmp_skip"]
        )
        plan = cleaner.scan_target(options, now=self.now)

        self.assertEqual(self.relative_names(plan), ["old.tmp"])
        self.assertTrue(os.path.exists(self.path("keep.tmp")))
        self.assertTrue(os.path.exists(self.path("tmp_skip", "old.tmp")))

    def test_no_recursive_ignores_nested_directories(self) -> None:
        """проверяет, что без рекурсии вложенные файлы не попадают в план."""
        write_file(self.path("top.tmp"), age_days=10, now=self.now)
        write_file(self.path("nested", "old.tmp"), age_days=10, now=self.now)

        plan = cleaner.scan_target(
            make_options(self.target, categories=["temp"], recursive=False),
            now=self.now,
        )

        self.assertEqual(self.relative_names(plan), ["top.tmp"])
        self.assertTrue(os.path.exists(self.path("nested", "old.tmp")))

    def test_matched_directory_is_removed_with_all_contents(self) -> None:
        """проверяет, что старая временная папка удаляется целиком вместе с обычными файлами внутри."""
        write_file(
            self.path("tmp_old", "inside.txt"),
            content="12345",
            age_days=12,
            now=self.now,
        )
        write_file(
            self.path("tmp_old", "sub", "more.bin"),
            content="1234567890",
            age_days=12,
            now=self.now,
        )
        set_age(self.path("tmp_old", "sub"), 12, self.now)
        set_age(self.path("tmp_old"), 12, self.now)

        plan = cleaner.scan_target(
            make_options(self.target, categories=["temp"]), now=self.now
        )

        self.assertEqual(self.relative_names(plan), ["tmp_old"])
        row = plan["candidates"][0]
        self.assertEqual(row["kind"], "dir")
        self.assertEqual(row["size"], 15)
        self.assertIn("внутри файлов: 2", row["reason"])

        cleaner.delete_items(plan)

        self.assertFalse(os.path.exists(self.path("tmp_old")))
        self.assertEqual(row["status"], "deleted")

    def test_no_dirs_flag_keeps_directory_but_deletes_matching_files(self) -> None:
        """проверяет, что с --no-dirs папка остаётся, а подходящий файл внутри удаляется."""
        write_file(self.path("tmp_old", "a.tmp"), age_days=12, now=self.now)
        set_age(self.path("tmp_old"), 12, self.now)

        options = make_options(
            self.target, categories=["temp"], remove_dirs=False, dry_run=False
        )
        plan = cleaner.scan_target(options, now=self.now)

        self.assertEqual(self.relative_names(plan), ["tmp_old/a.tmp"])
        self.assertEqual(plan["candidates"][0]["kind"], "file")

        cleaner.delete_items(plan)

        self.assertTrue(os.path.isdir(self.path("tmp_old")))
        self.assertFalse(os.path.exists(self.path("tmp_old", "a.tmp")))

    def test_fresh_file_inside_directory_blocks_directory_removal(self) -> None:
        """проверяет, что папка со свежим файлом не удаляется целиком, но старый файл внутри чистится."""
        write_file(self.path("temp_mixed", "old.tmp"), age_days=12, now=self.now)
        write_file(self.path("temp_mixed", "new.tmp"), age_days=1, now=self.now)
        set_age(self.path("temp_mixed"), 12, self.now)

        plan = cleaner.scan_target(
            make_options(self.target, categories=["temp"], dry_run=False), now=self.now
        )

        self.assertEqual(self.relative_names(plan), ["temp_mixed/old.tmp"])
        skipped = [row for row in plan["skipped"] if row["relative"] == "temp_mixed"]
        self.assertEqual(len(skipped), 1)
        self.assertIn("новее порога", skipped[0]["reason"])

        cleaner.delete_items(plan)

        self.assertTrue(os.path.isdir(self.path("temp_mixed")))
        self.assertTrue(os.path.exists(self.path("temp_mixed", "new.tmp")))
        self.assertFalse(os.path.exists(self.path("temp_mixed", "old.tmp")))

    def test_excluded_file_blocks_directory_removal_but_other_files_are_cleaned(
        self,
    ) -> None:
        """проверяет, что папка с исключённым файлом остаётся, а другой старый файл в ней удаляется."""
        write_file(self.path("tmp_keep", "keep.txt"), age_days=12, now=self.now)
        write_file(self.path("tmp_keep", "old.tmp"), age_days=12, now=self.now)
        set_age(self.path("tmp_keep"), 12, self.now)

        options = make_options(
            self.target, categories=["temp"], exclude=["keep*"], dry_run=False
        )
        plan = cleaner.scan_target(options, now=self.now)

        self.assertEqual(self.relative_names(plan), ["tmp_keep/old.tmp"])
        skipped = [row for row in plan["skipped"] if row["relative"] == "tmp_keep"]
        self.assertEqual(len(skipped), 1)
        self.assertIn("исключённый путь", skipped[0]["reason"])

        cleaner.delete_items(plan)

        self.assertTrue(os.path.isdir(self.path("tmp_keep")))
        self.assertTrue(os.path.exists(self.path("tmp_keep", "keep.txt")))
        self.assertFalse(os.path.exists(self.path("tmp_keep", "old.tmp")))

    def test_protected_file_and_directory_are_not_deleted(self) -> None:
        """проверяет, что служебный файл и папка отчётов защищены от удаления."""
        secret = self.path("secret.tmp")
        report_dir = self.path("tmp_report")
        write_file(secret, age_days=12, now=self.now)
        write_file(os.path.join(report_dir, "report.txt"), age_days=12, now=self.now)
        set_age(report_dir, 12, self.now)

        options = make_options(
            self.target, categories=["temp"], protected_paths=[secret, report_dir]
        )
        plan = cleaner.scan_target(options, now=self.now)

        self.assertEqual(plan["candidates"], [])
        reasons = " ".join(row["reason"] for row in plan["skipped"])
        self.assertIn("служебный файл", reasons)
        self.assertIn("служебная папка", reasons)
        self.assertTrue(os.path.exists(secret))
        self.assertTrue(os.path.exists(os.path.join(report_dir, "report.txt")))

    def test_target_folder_itself_is_never_a_candidate(self) -> None:
        """проверяет, что целевая папка не удаляется, даже если её имя подходит под маску temp_*."""
        with tempfile.TemporaryDirectory(prefix="temp_case_") as target:
            write_file(os.path.join(target, "old.tmp"), age_days=12, now=self.now)
            set_age(target, 12, self.now)

            plan = cleaner.scan_target(
                make_options(target, categories=["temp"], dry_run=False), now=self.now
            )

            self.assertEqual(
                [row["relative"] for row in plan["candidates"]], ["old.tmp"]
            )
            cleaner.delete_items(plan)
            self.assertTrue(os.path.isdir(target))

    def test_delete_items_marks_permission_error_and_continues(self) -> None:
        """проверяет, что ошибка удаления одного файла не мешает удалить второй и попадает в статус."""
        first = self.path("a.tmp")
        second = self.path("b.tmp")
        write_file(first, age_days=10, now=self.now)
        write_file(second, age_days=10, now=self.now)
        plan = cleaner.scan_target(
            make_options(self.target, categories=["temp"], dry_run=False), now=self.now
        )

        real_remove = os.remove

        def fake_remove(path: str) -> None:
            if os.path.normcase(path) == os.path.normcase(second):
                raise PermissionError(13, "доступ запрещён")
            real_remove(path)

        with patch("cleaner.os.remove", side_effect=fake_remove):
            cleaner.delete_items(plan)

        by_name = {row["relative"]: row for row in plan["candidates"]}
        self.assertEqual(by_name["a.tmp"]["status"], "deleted")
        self.assertFalse(os.path.exists(first))
        self.assertEqual(by_name["b.tmp"]["status"], "error")
        self.assertIn("не удалось удалить", by_name["b.tmp"]["reason"])
        self.assertTrue(os.path.exists(second))

    def test_symlink_entries_are_skipped(self) -> None:
        """проверяет ветку пропуска символьных ссылок через подмену проверки islink."""
        link = self.path("link.tmp")
        write_file(link, age_days=10, now=self.now)
        link_key = os.path.normcase(os.path.abspath(link))

        def fake_islink(path: str) -> bool:
            return os.path.normcase(os.path.abspath(path)) == link_key

        with patch("cleaner.os.path.islink", side_effect=fake_islink):
            plan = cleaner.scan_target(
                make_options(self.target, categories=["temp"], dry_run=False),
                now=self.now,
            )

        self.assertEqual(plan["candidates"], [])
        self.assertEqual(len(plan["skipped"]), 1)
        self.assertIn("символьная ссылка", plan["skipped"][0]["reason"])
        self.assertTrue(os.path.exists(link))


if __name__ == "__main__":
    unittest.main()
