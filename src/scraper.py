"""
Scraper for MDW (Mon Dossier Web) - Université de Lorraine.
Uses Playwright to navigate the Vaadin 8 application and extract grades.
"""

import logging
import re
from playwright.sync_api import Page, TimeoutError as PlaywrightTimeout

logger = logging.getLogger(__name__)

CAS_LOGIN_URL = "https://mdw.univ-lorraine.fr/"
MDW_NOTES_URL = "https://mdw.univ-lorraine.fr/#!notesView"

# Table columns in the detail notes view:
# Code | Libellé | Session 1 | Résultat | Session 2 | Résultat | Rang
COL_CODE = 0
COL_LABEL = 1
COL_SESSION1 = 2
COL_RESULT1 = 3
COL_SESSION2 = 4
COL_RESULT2 = 5
COL_RANK = 6


def login_cas(page: Page, username: str, password: str) -> bool:
    """Authenticate via CAS (Central Authentication Service)."""
    logger.info("Navigating to MDW (will redirect to CAS login)...")
    page.goto(CAS_LOGIN_URL, wait_until="networkidle", timeout=30000)

    if "auth.univ-lorraine.fr" in page.url or "login" in page.url.lower():
        logger.info("CAS login page detected, entering credentials...")
        page.fill("#username", username)
        page.fill("#password", password)
        page.click("#submitBtn")

        try:
            page.wait_for_url("**/mdw.univ-lorraine.fr/**", timeout=15000)
            logger.info("CAS login successful!")
            return True
        except PlaywrightTimeout:
            logger.error("Login failed - timeout waiting for redirect to MDW")
            return False
    elif "mdw.univ-lorraine.fr" in page.url:
        logger.info("Already logged in (session still valid)")
        return True
    else:
        logger.error(f"Unexpected URL after navigation: {page.url}")
        return False


def navigate_to_notes(page: Page) -> bool:
    """Navigate to the detailed notes view for 3ème année."""
    logger.info("Navigating to notes view...")
    page.goto(MDW_NOTES_URL, wait_until="networkidle", timeout=30000)
    page.wait_for_timeout(3000)

    try:
        page.wait_for_selector(".v-app", timeout=10000)
        logger.info("Vaadin app loaded")
    except PlaywrightTimeout:
        logger.error("Vaadin app did not load")
        return False

    page.wait_for_timeout(3000)

    # Click on "3ème année" to open the detail view
    try:
        _click_formation(page)
        return True
    except Exception as e:
        logger.error(f"Failed to navigate to notes: {e}")
        return False


def _click_formation(page: Page):
    """Click on the correct formation to open the detail notes view."""
    page.wait_for_timeout(2000)

    selectors_to_try = [
        "text=Ingénieur Télécom",
        "text=3ème année",
        "text=3A",
        "text=APP",
    ]

    for selector in selectors_to_try:
        try:
            element = page.locator(selector).first
            if element.is_visible(timeout=2000):
                logger.info(f"Found formation element: {selector}")
                element.click()
                page.wait_for_timeout(3000)
                return
        except Exception:
            continue

    logger.warning("Could not find specific formation link - page may already show notes")


def extract_grades(page: Page) -> list[dict]:
    """
    Extract grades from the detail notes view.
    Focuses on the modal/detail table (not the summary list).
    Returns a list of structured grade dictionaries.
    """
    logger.info("Extracting grades from page...")
    page.wait_for_timeout(2000)

    # Save debug screenshot
    page.screenshot(path="screenshots/grades_page.png", full_page=True)
    logger.info("Screenshot saved to screenshots/grades_page.png")

    grades = []

    # The detail view is shown in a modal/popup with a table
    # Look for table rows in the detail view
    rows = page.query_selector_all("table tr")

    if not rows:
        rows = page.query_selector_all(".v-table-body tr, .v-treetable-body tr")

    for row in rows:
        cells = row.query_selector_all("td")
        if len(cells) < 3:
            continue

        texts = [cell.inner_text().strip() for cell in cells]

        # Skip empty rows
        if not any(t for t in texts):
            continue

        code = texts[COL_CODE] if len(texts) > COL_CODE else ""
        label = texts[COL_LABEL] if len(texts) > COL_LABEL else ""
        session1 = texts[COL_SESSION1] if len(texts) > COL_SESSION1 else ""
        result1 = texts[COL_RESULT1] if len(texts) > COL_RESULT1 else ""
        session2 = texts[COL_SESSION2] if len(texts) > COL_SESSION2 else ""
        result2 = texts[COL_RESULT2] if len(texts) > COL_RESULT2 else ""
        rank = texts[COL_RANK] if len(texts) > COL_RANK else ""

        # Determine the grade value: prefer session1 note
        grade_value = _parse_grade(session1) or _parse_grade(session2)

        grade_entry = {
            "code": code,
            "label": label,
            "session1": session1,
            "result1": result1,
            "session2": session2,
            "result2": result2,
            "rank": rank,
            "grade": grade_value,
            "has_grade": grade_value != "",
        }
        grades.append(grade_entry)

    # Filter: keep only rows from the detail view (those with proper course codes)
    # Detail view codes look like: 9JEJ0N37, 9JEJ0N37EX, 0JUJ0N01, etc.
    detail_grades = [g for g in grades if _is_detail_row(g["code"])]

    if detail_grades:
        grades = detail_grades
        logger.info(f"Filtered to {len(grades)} detail entries")
    else:
        logger.warning("Could not identify detail rows, keeping all entries")

    logger.info(f"Extracted {len(grades)} grade entries")

    graded = [g for g in grades if g["has_grade"]]
    logger.info(f"  → {len(graded)} with actual grades")
    for g in graded:
        logger.info(f"  📝 {g['label']}: {g['grade']}")

    return grades


def _parse_grade(text: str) -> str:
    """Parse a grade value from text (e.g., '15.5', '7', '12,5')."""
    if not text:
        return ""
    # Match numbers like 15.5, 7, 12,5, 20
    match = re.match(r'^(\d{1,2}(?:[.,]\d{1,2})?)$', text.strip())
    if match:
        return match.group(1).replace(',', '.')
    return ""


def _is_detail_row(code: str) -> bool:
    """Check if a code belongs to the detail notes view (not the summary list)."""
    if not code:
        return False
    # Detail codes are alphanumeric like 9JEJ0N37, 0JUJ0N01, 9JEJ0N37EX
    # Summary codes look like years (2025/2026) or contain slashes (9JINJ0/502)
    if "/" in code:
        return False
    if re.match(r'^\d{4}/', code):
        return False
    # Must start with a digit and contain letters
    if re.match(r'^\d+[A-Z]', code):
        return True
    return False


def scrape_grades(page: Page, username: str, password: str) -> list[dict] | None:
    """
    Full scraping pipeline: login → navigate → extract.
    Returns list of grades or None on failure.
    """
    if not login_cas(page, username, password):
        return None

    if not navigate_to_notes(page):
        return None

    return extract_grades(page)
