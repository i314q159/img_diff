"""Extract the a-side and b-side image paths from a diff report.

All paths are resolved from the project root (the directory containing
pyproject.toml), so the script works no matter which directory it is
launched from.  The report is read from ``output/a_b.json`` and the paths
for each side are written to ``output/a.txt`` and ``output/b.txt``, one
path per line.
"""

from __future__ import annotations

import json
from pathlib import Path


def find_project_root() -> Path:
    for directory in Path(__file__).resolve().parents:
        if (directory / "pyproject.toml").is_file():
            return directory
    raise RuntimeError("could not locate the project root (pyproject.toml)")


PROJECT_ROOT = find_project_root()
OUTPUT_DIR = PROJECT_ROOT / "output"
SOURCE = OUTPUT_DIR / "a_b.json"
OUTPUTS = {"a": OUTPUT_DIR / "a.txt", "b": OUTPUT_DIR / "b.txt"}


def extract_paths(report: dict, side: str) -> list[str]:
    values: list[str] = []
    if "duplicates" in report:
        for group in report["duplicates"]:
            if "paths" in group:  # one-directory report
                values.extend(group["paths"])
            else:  # two-directory report
                values.extend(group.get(side, []))
    else:  # older two-directory report using flat "matches"
        for match in report.get("matches", []):
            path = match.get(side)
            if path:
                values.append(path)

    paths: list[str] = []
    seen: set[str] = set()
    for path in values:
        if path in seen:
            continue
        seen.add(path)
        paths.append(path)
    return paths


def main() -> None:
    # utf-8-sig also accepts files written with a UTF-8 BOM.
    report = json.loads(SOURCE.read_text(encoding="utf-8-sig"))
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for side, output in OUTPUTS.items():
        paths = extract_paths(report, side)
        output.write_text("\n".join(paths) + ("\n" if paths else ""), encoding="utf-8")
        print(f"Wrote {len(paths)} paths to {output.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
