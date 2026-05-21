"""Bank lint — author-time guard rails for data/banks/*.yaml.

Run from the backend dir:
    .venv/bin/python -m scripts.lint_banks

Checks (all per-topic):

  1. Every question has an id, text, concept, kind.
  2. `text` is at most MAX_WORDS words (defaults to 12, per Open Assistant
     issue #3010 — they observed user fatigue past ~10).
  3. `id`s are unique within a bank.
  4. `prereqs` only reference concepts that are `unlocks` of some OTHER
     entry in the same bank — i.e., the DAG is internally consistent.
  5. At least one entry has `kind=intro` and `prereqs=[]` (otherwise
     empty-thread chips will be empty).
  6. `kind` is in the allowed set from schemas.QuestionKind.

Exit code is non-zero on any violation so this can run in CI later.

This is intentionally lightweight — no fancy framework, no heavy deps.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import get_args

import yaml

# Add app package to path so we can import the allowed-kinds enum without
# spinning up the FastAPI app or its env-dependent modules.
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.schemas import QuestionKind  # noqa: E402

BANKS_DIR = ROOT / "data" / "banks"
MAX_WORDS = 12
ALLOWED_KINDS = set(get_args(QuestionKind))


def _word_count(text: str) -> int:
    return len(text.split())


def lint_bank(path: Path) -> list[str]:
    """Return a list of human-readable violation strings (empty list = ok)."""
    violations: list[str] = []
    raw = yaml.safe_load(path.read_text())
    if not isinstance(raw, list):
        return [f"{path.name}: root is not a list"]

    seen_ids: set[str] = set()
    all_unlocks: set[str] = set()
    intro_count = 0

    for i, entry in enumerate(raw):
        prefix = f"{path.name}[{i}]"
        if not isinstance(entry, dict):
            violations.append(f"{prefix}: not a mapping")
            continue
        qid = entry.get("id")
        text = entry.get("text", "")
        kind = entry.get("kind")
        concept = entry.get("concept")
        prereqs = entry.get("prereqs", []) or []
        unlocks = entry.get("unlocks", []) or []

        # 1 — required fields
        if not qid:
            violations.append(f"{prefix}: missing `id`")
        if not text:
            violations.append(f"{prefix}: missing `text`")
        if not concept:
            violations.append(f"{prefix}[{qid}]: missing `concept` (v3)")
        if not kind:
            violations.append(f"{prefix}[{qid}]: missing `kind` (v3)")

        # 6 — kind in allowed set
        if kind and kind not in ALLOWED_KINDS:
            violations.append(
                f"{prefix}[{qid}]: kind={kind!r} not in {sorted(ALLOWED_KINDS)}"
            )

        # 2 — word limit (Open Assistant rule)
        wc = _word_count(text)
        if wc > MAX_WORDS:
            violations.append(
                f"{prefix}[{qid}]: text is {wc} words (max {MAX_WORDS}): {text!r}"
            )

        # 3 — id uniqueness
        if qid in seen_ids:
            violations.append(f"{prefix}: duplicate id {qid!r}")
        if qid:
            seen_ids.add(qid)

        # accumulate for cross-checks below
        all_unlocks.update(unlocks or ([concept] if concept else []))
        if kind == "intro" and not prereqs:
            intro_count += 1

    # 4 — prereq referential integrity
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        qid = entry.get("id")
        for p in entry.get("prereqs", []) or []:
            if p not in all_unlocks:
                violations.append(
                    f"{path.name}[{qid}]: prereq {p!r} is never unlocked by any entry"
                )

    # 5 — at least one cold-start intro
    if intro_count == 0:
        violations.append(
            f"{path.name}: no entry with kind=intro AND prereqs=[] — "
            "empty-thread chips will be empty"
        )

    return violations


def main() -> int:
    if not BANKS_DIR.exists():
        print(f"banks dir not found: {BANKS_DIR}")
        return 2

    total = 0
    for yaml_path in sorted(BANKS_DIR.glob("*.yaml")):
        violations = lint_bank(yaml_path)
        if violations:
            print(f"\n✗ {yaml_path.name}")
            for v in violations:
                print(f"    {v}")
            total += len(violations)
        else:
            with yaml_path.open() as f:
                qs = yaml.safe_load(f)
            print(f"✓ {yaml_path.name}  ({len(qs)} questions OK)")

    if total:
        print(f"\nFAIL: {total} violation(s) total")
        return 1
    print("\nAll banks lint clean.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
