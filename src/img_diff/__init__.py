"""Find identical images between two directories."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Iterator, Sequence

IMAGE_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".avif",
        ".bmp",
        ".gif",
        ".ico",
        ".jfif",
        ".jpeg",
        ".jpg",
        ".png",
        ".tif",
        ".tiff",
        ".webp",
    }
)

_CHUNK_SIZE = 1024 * 1024


def iter_images(
    root: Path, *, recursive: bool = True, min_size: int = 0
) -> Iterator[Path]:
    """Yield image files under *root*, sorted for deterministic output.

    Files smaller than *min_size* are skipped; the default of 0 keeps
    everything, including empty files.
    """
    pattern = "**/*" if recursive else "*"
    for path in sorted(root.glob(pattern)):
        if not path.is_file() or path.suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        if min_size:
            try:
                if path.stat().st_size < min_size:
                    continue
            except OSError as exc:
                _warn(f"skipping {_display(path)}: {exc}")
                continue
        yield path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(_CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _group_by_size(files: Sequence[Path]) -> dict[int, list[Path]]:
    """Bucket files by byte size, warning about unreadable ones."""
    by_size: dict[int, list[Path]] = defaultdict(list)
    for path in files:
        try:
            by_size[path.stat().st_size].append(path)
        except OSError as exc:
            _warn(f"skipping {_display(path)}: {exc}")
    return by_size


def _group_by_digest(files: Sequence[Path]) -> dict[str, list[Path]]:
    """Bucket files by SHA-256, warning about unreadable ones."""
    by_digest: dict[str, list[Path]] = defaultdict(list)
    for path in files:
        try:
            by_digest[sha256_file(path)].append(path)
        except OSError as exc:
            _warn(f"skipping {_display(path)}: {exc}")
    return by_digest


def find_exact_duplicate_groups(files: Sequence[Path]) -> list[list[Path]]:
    """Group byte-identical images within one directory.

    Files are hashed at most once, and only when another file shares
    their size.
    """
    groups: list[list[Path]] = []
    for candidates in _group_by_size(files).values():
        if len(candidates) < 2:
            continue
        for digest_group in _group_by_digest(candidates).values():
            if len(digest_group) >= 2:
                groups.append(sorted(digest_group))
    groups.sort(key=lambda paths: str(paths[0]))
    return groups


def find_exact_groups(
    a_files: Sequence[Path], b_files: Sequence[Path]
) -> list[tuple[list[Path], list[Path]]]:
    """Group identical images that appear on both sides.

    Returns one ``(a_paths, b_paths)`` tuple per distinct content, with
    both lists sorted.  Grouping by digest directly keeps memory linear
    in the number of files; enumerating every a x b pair would grow
    quadratically when a content has many copies on each side.
    """
    b_by_size = _group_by_size(b_files)
    groups: list[tuple[list[Path], list[Path]]] = []
    for size, a_candidates in _group_by_size(a_files).items():
        b_candidates = b_by_size.get(size)
        if not b_candidates:
            continue
        a_by_digest = _group_by_digest(a_candidates)
        b_by_digest = _group_by_digest(b_candidates)
        for digest, a_paths in a_by_digest.items():
            b_paths = b_by_digest.get(digest)
            if b_paths:
                groups.append((sorted(a_paths), sorted(b_paths)))
    groups.sort(key=lambda group: str(group[0][0]))
    return groups


def render_groups(
    groups: Sequence[tuple[Sequence[Path], Sequence[Path]]],
    a_count: int,
    b_count: int,
) -> str:
    if not groups:
        return "No matching images found."

    b_by_a: dict[Path, Sequence[Path]] = {}
    for a_paths, b_paths in groups:
        for a_path in a_paths:
            b_by_a[a_path] = b_paths

    lines: list[str] = []
    for a_path in sorted(b_by_a):
        lines.append(_display(a_path))
        lines.extend(f"    = {_display(path)}" for path in b_by_a[a_path])
        lines.append("")

    matched_a = sum(len(a_paths) for a_paths, _ in groups)
    matched_b = sum(len(b_paths) for _, b_paths in groups)
    pairs = sum(len(a_paths) * len(b_paths) for a_paths, b_paths in groups)
    pair_noun = "pair" if pairs == 1 else "pairs"
    lines.append(
        f"Matched {_images_phrase(matched_a, a_count)} in a and "
        f"{_images_phrase(matched_b, b_count)} in b "
        f"({pairs} {pair_noun})."
    )
    return "\n".join(lines)


def render_single_text(
    groups: Sequence[Sequence[Path]], image_count: int
) -> str:
    if not groups:
        return "No duplicate images found."

    lines: list[str] = []
    for paths in groups:
        ordered = sorted(paths)
        lines.append(_display(ordered[0]))
        lines.extend(f"    = {_display(path)}" for path in ordered[1:])
        lines.append("")

    matched = sum(len(paths) for paths in groups)
    pair_noun = "pair" if matched - len(groups) == 1 else "pairs"
    lines.append(
        f"Matched {_images_phrase(matched, image_count)} in a "
        f"({matched - len(groups)} {pair_noun})."
    )
    return "\n".join(lines)


def _images_phrase(matched: int, total: int) -> str:
    noun = "image" if total == 1 else "images"
    return f"{matched} of {total} {noun}"


def build_report(
    groups: Sequence[tuple[Sequence[Path], Sequence[Path]]],
    a_count: int,
    b_count: int,
    *,
    a_dir: Path,
    b_dir: Path,
) -> dict:
    return {
        "mode": "pair",
        "a_dir": str(a_dir),
        "b_dir": str(b_dir),
        "duplicates": [
            {
                "a": [_display(path) for path in a_paths],
                "b": [_display(path) for path in b_paths],
            }
            for a_paths, b_paths in groups
        ],
        "summary": {
            "a_images": a_count,
            "b_images": b_count,
            "matched_a": sum(len(a_paths) for a_paths, _ in groups),
            "matched_b": sum(len(b_paths) for _, b_paths in groups),
            "groups": len(groups),
            "pairs": sum(
                len(a_paths) * len(b_paths)
                for a_paths, b_paths in groups
            ),
        },
    }


def build_single_report(
    groups: Sequence[Sequence[Path]],
    image_count: int,
    *,
    a_dir: Path,
) -> dict:
    return {
        "mode": "single",
        "a_dir": str(a_dir),
        "b_dir": None,
        "duplicates": [
            {
                "paths": [_display(path) for path in paths],
            }
            for paths in groups
        ],
        "summary": {
            "images": image_count,
            "matched": sum(len(paths) for paths in groups),
            "groups": len(groups),
        },
    }


def _display(path: Path) -> str:
    try:
        return str(path.relative_to(Path.cwd()))
    except ValueError:
        return str(path)


def _warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="img-diff",
        description=(
            "Find identical images, recursively. With one directory, find "
            "duplicates inside it; with two directories, find images that "
            "appear in both. Names and file locations do not need to match."
        ),
    )
    parser.add_argument(
        "a_dir",
        type=Path,
        help="directory to scan (relative or absolute path)",
    )
    parser.add_argument(
        "b_dir",
        nargs="?",
        default=None,
        type=Path,
        help=(
            "second directory (relative or absolute path); "
            "omit to find duplicates within a_dir"
        ),
    )
    parser.add_argument(
        "-r",
        "--recursive",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="search subdirectories (default: on)",
    )
    parser.add_argument(
        "--min-size",
        type=int,
        default=0,
        metavar="BYTES",
        help="ignore images smaller than BYTES (default: 0)",
    )
    parser.add_argument(
        "--json", action="store_true", help="print the results as JSON"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    a_dir: Path = args.a_dir
    b_dir: Path | None = args.b_dir
    for directory in (a_dir, b_dir):
        if directory is not None and not directory.is_dir():
            parser.error(f"not a directory: {directory}")
    if args.min_size < 0:
        parser.error("--min-size must be >= 0")

    if b_dir is not None:
        a_resolved = a_dir.resolve()
        b_resolved = b_dir.resolve()
        if (
            a_resolved == b_resolved
            or a_resolved.is_relative_to(b_resolved)
            or b_resolved.is_relative_to(a_resolved)
        ):
            parser.error(
                "a and b must be separate directories without overlap"
            )

    a_files = list(
        iter_images(
            a_dir, recursive=args.recursive, min_size=args.min_size
        )
    )

    if b_dir is None:
        # One directory: group duplicate images inside it.
        groups = find_exact_duplicate_groups(a_files)

        if args.json:
            report = build_single_report(
                groups,
                len(a_files),
                a_dir=a_dir,
            )
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(render_single_text(groups, len(a_files)))
        return 0

    # Two directories: look for images present on both sides.
    b_files = list(
        iter_images(
            b_dir, recursive=args.recursive, min_size=args.min_size
        )
    )
    groups = find_exact_groups(a_files, b_files)

    if args.json:
        report = build_report(
            groups,
            len(a_files),
            len(b_files),
            a_dir=a_dir,
            b_dir=b_dir,
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render_groups(groups, len(a_files), len(b_files)))
    return 0
