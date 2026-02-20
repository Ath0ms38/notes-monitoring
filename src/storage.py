"""
Storage module: saves grades to JSON and detects new grades.
"""

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).parent.parent / "data"
GRADES_FILE = DATA_DIR / "grades.json"


def load_previous_grades() -> list[dict]:
    """Load previously saved grades from disk."""
    if not GRADES_FILE.exists():
        logger.info("No previous grades file found")
        return []

    try:
        with open(GRADES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            logger.info(f"Loaded {len(data)} previous grade entries")
            return data
    except (json.JSONDecodeError, IOError) as e:
        logger.error(f"Error loading grades file: {e}")
        return []


def save_grades(grades: list[dict]):
    """Save current grades to disk."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    with open(GRADES_FILE, "w", encoding="utf-8") as f:
        json.dump(grades, f, ensure_ascii=False, indent=2)

    logger.info(f"Saved {len(grades)} grade entries to {GRADES_FILE}")


def find_new_grades(current: list[dict], previous: list[dict]) -> list[dict]:
    """
    Compare current grades with previous grades.
    Detects:
    - New subjects that didn't exist before
    - Subjects that now have a grade but didn't before
    - Grade values that changed
    Returns list of new/changed grade entries.
    """
    if not previous:
        logger.info("First run detected, saving baseline (no alerts)")
        return []

    # Build lookup of previous grades by code
    prev_by_code = {}
    for g in previous:
        code = g.get("code", "")
        if code:
            prev_by_code[code] = g

    new_grades = []
    for g in current:
        code = g.get("code", "")
        if not code:
            continue

        current_grade = g.get("grade", "")
        if not current_grade:
            continue  # Only alert on actual grades

        prev = prev_by_code.get(code)
        if prev is None:
            # New subject entirely
            logger.info(f"New subject: {g.get('label', code)} = {current_grade}")
            new_grades.append(g)
        elif prev.get("grade", "") != current_grade:
            # Grade changed or newly appeared
            old_grade = prev.get("grade", "(vide)")
            logger.info(f"Grade changed: {g.get('label', code)}: {old_grade} → {current_grade}")
            new_grades.append(g)

    if new_grades:
        logger.info(f"Found {len(new_grades)} new/changed grade(s)!")
    else:
        logger.info("No new grades detected")

    return new_grades


def _grade_signature(grade: dict) -> str:
    """Create a unique signature for a grade entry."""
    return f"{grade.get('code', '')}|{grade.get('grade', '')}"
