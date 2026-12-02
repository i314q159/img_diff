"""Tests for the image comparison logic."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from img_diff import (
    build_report,
    find_exact_duplicate_groups,
    find_exact_groups,
    iter_images,
    main,
    render_groups,
    render_single_text,
)


class TempDirTestCase(unittest.TestCase):
    """Give each test its own temporary directory."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def write(self, relative: str, content: bytes) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path


class IterImagesTest(TempDirTestCase):
    def test_recursive_by_default(self) -> None:
        top = self.write("a/top.png", b"x")
        nested = self.write("a/sub/nested.png", b"x")
        self.assertEqual(
            sorted(iter_images(self.root / "a")), sorted([top, nested])
        )

    def test_non_recursive_skips_subdirectories(self) -> None:
        top = self.write("a/top.png", b"x")
        self.write("a/sub/nested.png", b"x")
        self.assertEqual(
            list(iter_images(self.root / "a", recursive=False)), [top]
        )

    def test_uppercase_extension_is_recognized(self) -> None:
        upper = self.write("a/photo.PNG", b"x")
        self.assertEqual(list(iter_images(self.root / "a")), [upper])

    def test_non_image_files_are_ignored(self) -> None:
        self.write("a/notes.txt", b"x")
        self.assertEqual(list(iter_images(self.root / "a")), [])

    def test_min_size_excludes_smaller_files(self) -> None:
        self.write("a/empty.png", b"")
        kept = self.write("a/photo.png", b"x")
        self.assertEqual(
            list(iter_images(self.root / "a", min_size=1)), [kept]
        )


class FindExactDuplicateGroupsTest(TempDirTestCase):
    def test_groups_identical_files_across_subdirectories(self) -> None:
        x = self.write("a/x.png", b"same")
        y = self.write("a/sub/y.png", b"same")
        self.write("a/other.png", b"different")

        groups = find_exact_duplicate_groups(
            list(iter_images(self.root / "a"))
        )

        self.assertEqual(len(groups), 1)
        self.assertEqual(sorted(groups[0]), sorted([x, y]))

    def test_same_size_different_content_is_not_grouped(self) -> None:
        self.write("a/one.png", b"abcd")
        self.write("a/two.png", b"abce")

        groups = find_exact_duplicate_groups(
            list(iter_images(self.root / "a"))
        )

        self.assertEqual(groups, [])

    def test_empty_files_are_matched_by_default(self) -> None:
        one = self.write("a/one.png", b"")
        two = self.write("a/two.png", b"")

        groups = find_exact_duplicate_groups(
            list(iter_images(self.root / "a"))
        )

        self.assertEqual(len(groups), 1)
        self.assertEqual(sorted(groups[0]), sorted([one, two]))

    def test_min_size_removes_empty_files(self) -> None:
        self.write("a/one.png", b"")
        self.write("a/two.png", b"")

        groups = find_exact_duplicate_groups(
            list(iter_images(self.root / "a", min_size=1))
        )

        self.assertEqual(groups, [])

    def test_unique_files_are_not_groups(self) -> None:
        self.write("a/one.png", b"one")
        self.write("a/two.png", b"two")

        groups = find_exact_duplicate_groups(
            list(iter_images(self.root / "a"))
        )

        self.assertEqual(groups, [])


class FindExactGroupsTest(TempDirTestCase):
    def test_groups_shared_content(self) -> None:
        a = self.write("a/dup.png", b"same")
        self.write("a/only.png", b"aaa")
        b1 = self.write("b/copy1.png", b"same")
        b2 = self.write("b/copy2.png", b"same")
        self.write("b/other.png", b"bbb")

        groups = find_exact_groups(
            list(iter_images(self.root / "a")),
            list(iter_images(self.root / "b")),
        )

        self.assertEqual(len(groups), 1)
        a_paths, b_paths = groups[0]
        self.assertEqual(a_paths, [a])
        self.assertEqual(b_paths, sorted([b1, b2]))

    def test_no_shared_content(self) -> None:
        self.write("a/one.png", b"aaa")
        self.write("b/one.png", b"bbb")

        groups = find_exact_groups(
            list(iter_images(self.root / "a")),
            list(iter_images(self.root / "b")),
        )

        self.assertEqual(groups, [])

    def test_report_counts_cross_product_pairs(self) -> None:
        self.write("a/dup.png", b"same")
        b1 = self.write("b/copy1.png", b"same")
        b2 = self.write("b/copy2.png", b"same")
        groups = find_exact_groups(
            list(iter_images(self.root / "a")),
            list(iter_images(self.root / "b")),
        )

        report = build_report(
            groups,
            1,
            2,
            a_dir=self.root / "a",
            b_dir=self.root / "b",
        )

        self.assertEqual(report["mode"], "pair")
        self.assertEqual(len(report["duplicates"]), 1)
        self.assertEqual(
            report["summary"],
            {
                "a_images": 1,
                "b_images": 2,
                "matched_a": 1,
                "matched_b": 2,
                "groups": 1,
                "pairs": 2,
            },
        )
        self.assertEqual(
            report["duplicates"][0]["b"], [str(b1), str(b2)]
        )


class RenderTextTest(TempDirTestCase):
    def test_pair_output_lists_every_pair(self) -> None:
        self.write("a/dup.png", b"same")
        self.write("b/copy1.png", b"same")
        self.write("b/copy2.png", b"same")
        groups = find_exact_groups(
            list(iter_images(self.root / "a")),
            list(iter_images(self.root / "b")),
        )

        text = render_groups(groups, 1, 2)

        self.assertIn("= ", text)
        self.assertIn("(2 pairs).", text)

    def test_single_output_uses_equals_lines(self) -> None:
        self.write("a/x.png", b"same")
        self.write("a/sub/y.png", b"same")
        groups = find_exact_duplicate_groups(
            list(iter_images(self.root / "a"))
        )

        text = render_single_text(groups, 2)

        self.assertNotIn("Group ", text)
        self.assertIn("= ", text)
        self.assertIn("(1 pair).", text)

    def test_no_matches_message(self) -> None:
        self.assertEqual(render_groups([], 1, 1), "No matching images found.")
        self.assertEqual(
            render_single_text([], 1), "No duplicate images found."
        )


class MainTest(TempDirTestCase):
    def run_main(self, *argv: str) -> tuple[int, str]:
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            code = main(list(argv))
        return code, stdout.getvalue()

    def test_single_directory_json(self) -> None:
        self.write("a/x.png", b"same")
        self.write("a/y.png", b"same")

        code, out = self.run_main("--json", str(self.root / "a"))

        self.assertEqual(code, 0)
        report = json.loads(out)
        self.assertEqual(report["mode"], "single")
        self.assertEqual(len(report["duplicates"]), 1)
        self.assertEqual(
            report["summary"], {"images": 2, "matched": 2, "groups": 1}
        )

    def test_pair_json(self) -> None:
        self.write("a/x.png", b"same")
        self.write("b/y.png", b"same")

        code, out = self.run_main(
            "--json", str(self.root / "a"), str(self.root / "b")
        )

        self.assertEqual(code, 0)
        report = json.loads(out)
        self.assertEqual(report["mode"], "pair")
        self.assertEqual(report["summary"]["pairs"], 1)

    def test_same_directory_is_rejected(self) -> None:
        directory = self.root / "a"
        directory.mkdir()

        stderr = io.StringIO()
        with redirect_stderr(stderr), self.assertRaises(SystemExit) as ctx:
            main([str(directory), str(directory)])

        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("overlap", stderr.getvalue())

    def test_nested_directories_are_rejected(self) -> None:
        parent = self.root / "a"
        child = parent / "sub"
        child.mkdir(parents=True)

        stderr = io.StringIO()
        with redirect_stderr(stderr), self.assertRaises(SystemExit) as ctx:
            main([str(parent), str(child)])

        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("overlap", stderr.getvalue())

    def test_missing_directory_is_rejected(self) -> None:
        stderr = io.StringIO()
        with redirect_stderr(stderr), self.assertRaises(SystemExit) as ctx:
            main([str(self.root / "missing")])

        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("not a directory", stderr.getvalue())

    def test_negative_min_size_is_rejected(self) -> None:
        directory = self.root / "a"
        directory.mkdir()

        stderr = io.StringIO()
        with redirect_stderr(stderr), self.assertRaises(SystemExit) as ctx:
            main(["--min-size", "-1", str(directory)])

        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("--min-size", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
