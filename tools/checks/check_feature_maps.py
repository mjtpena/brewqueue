"""Verify that every UI feature has a feature map that still matches the code.

For each folder in web/src/features/ there must be docs/features/<name>.md, and
for each map:
- every path listed under "## Code" must exist;
- every data-testid it quotes must appear in that feature's own .tsx files
  (or in a .tsx file the map lists under "## Code");
- there must be no map without a feature folder (an orphan).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FEATURES_DIR = ROOT / "web" / "src" / "features"
MAPS_DIR = ROOT / "docs" / "features"

TESTID_IN_MAP = re.compile(r'data-testid="([a-z0-9-]+)"')
TESTID_IN_CODE = re.compile(r'data-testid=["\']([a-z0-9-]+)["\']')
CODE_PATH = re.compile(r"^- `([^`]+)`", re.MULTILINE)


def code_section(content: str) -> str:
    match = re.search(r"^## Code\s*$(.*?)(?=^## |\Z)", content, re.MULTILINE | re.DOTALL)
    return match.group(1) if match else ""


def check_maps(root: Path = ROOT) -> list[str]:
    """Return a list of drift errors between docs/features/*.md and web/src/features/*."""
    features_dir = root / "web" / "src" / "features"
    maps_dir = root / "docs" / "features"
    errors: list[str] = []
    features = sorted(p for p in features_dir.iterdir() if p.is_dir())

    for feat in features:
        map_path = maps_dir / f"{feat.name}.md"
        if not map_path.exists():
            errors.append(f"Missing feature map for feature '{feat.name}': {map_path}")
            continue
        content = map_path.read_text(encoding="utf-8")
        listed = CODE_PATH.findall(code_section(content))
        if not listed:
            errors.append(f"{map_path.name} lists no files under '## Code'")
        for rel in listed:
            if not (root / rel).is_file():
                errors.append(f"Stale path in {map_path.name}: {rel} does not exist")
        sources = set(feat.rglob("*.tsx")) | {
            root / rel for rel in listed if rel.endswith(".tsx") and (root / rel).is_file()
        }
        code_testids: set[str] = set()
        for tsx in sources:
            code_testids.update(TESTID_IN_CODE.findall(tsx.read_text(encoding="utf-8")))
        for tid in TESTID_IN_MAP.findall(content):
            if tid not in code_testids:
                errors.append(
                    f'Stale selector in {map_path.name}: data-testid="{tid}" not found in '
                    f"{feat.name}'s TSX"
                )

    names = {feat.name for feat in features}
    for map_path in sorted(maps_dir.glob("*.md")):
        if map_path.stem not in names:
            errors.append(f"Orphan feature map {map_path.name}: no web/src/features/{map_path.stem}/")
    return errors


def main() -> int:
    errs = check_maps()
    if errs:
        for err in errs:
            print("ERROR:", err, file=sys.stderr)
        return 1
    n = sum(1 for p in FEATURES_DIR.iterdir() if p.is_dir())
    print(f"Feature maps match the code ({n}/{n} features verified).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
