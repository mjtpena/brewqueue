"""Skill mirrors must match skills/ exactly, in both directions."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIRRORS = (".agents/skills", ".claude/skills")


def _tree(base: Path) -> dict[str, bytes]:
    return {
        p.relative_to(base).as_posix(): p.read_bytes() for p in sorted(base.rglob("*")) if p.is_file()
    }


def test_skill_mirrors_are_byte_identical_both_ways() -> None:
    canonical = _tree(ROOT / "skills")
    assert len([k for k in canonical if k.endswith("/SKILL.md")]) == 5
    for mirror in MIRRORS:
        copy = _tree(ROOT / mirror)
        missing = sorted(set(canonical) - set(copy))
        extra = sorted(set(copy) - set(canonical))
        changed = sorted(k for k in set(canonical) & set(copy) if canonical[k] != copy[k])
        assert not (missing or extra or changed), (
            f"{mirror} drifted from skills/: missing={missing} extra={extra} changed={changed}. "
            f"Fix: edit skills/ and copy it over {mirror}/."
        )
