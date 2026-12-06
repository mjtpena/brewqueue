"""The feature-map drift check must fail on the drift it claims to catch."""

from __future__ import annotations

import shutil
from pathlib import Path

from tools.checks.check_feature_maps import check_maps

ROOT = Path(__file__).resolve().parents[2]


def _copy_repo(tmp_path: Path) -> Path:
    for rel in ("docs/features", "web/src/features", "api"):
        shutil.copytree(ROOT / rel, tmp_path / rel)
    return tmp_path


def test_current_maps_match_the_code() -> None:
    assert check_maps() == []


def test_missing_code_path_and_orphan_map_are_caught(tmp_path: Path) -> None:
    root = _copy_repo(tmp_path)
    board = root / "docs" / "features" / "board.md"
    board.write_text(
        board.read_text(encoding="utf-8").replace(
            "- `web/src/features/board/state/useOpenOrders.ts`",
            "- `web/src/features/board/state/useDeletedHook.ts`",
        ),
        encoding="utf-8",
    )
    (root / "docs" / "features" / "kiosk.md").write_text("# Kiosk\n", encoding="utf-8")
    errors = check_maps(root)
    assert any("useDeletedHook.ts does not exist" in e for e in errors), errors
    assert any("Orphan feature map kiosk.md" in e for e in errors), errors


def test_selector_must_live_in_its_own_feature(tmp_path: Path) -> None:
    root = _copy_repo(tmp_path)
    menu = root / "docs" / "features" / "menu.md"
    menu.write_text(
        menu.read_text(encoding="utf-8") + '\n- Stray: `data-testid="order-card"`\n',
        encoding="utf-8",
    )
    errors = check_maps(root)
    assert errors == [
        'Stale selector in menu.md: data-testid="order-card" not found in menu\'s TSX'
    ]
