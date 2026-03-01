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

MAX_RETRIES = 3


def login_cas(page: Page, username: str, password: str) -> bool:
    """Authenticate via CAS (Central Authentication Service)."""
    logger.info("Navigating to MDW (will redirect to CAS login)...")
    page.goto(CAS_LOGIN_URL, wait_until="domcontentloaded", timeout=30000)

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
    page.goto(MDW_NOTES_URL, wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(3000)

    try:
        page.wait_for_selector(".v-app", timeout=10000)
        logger.info("Vaadin app loaded")
    except PlaywrightTimeout:
        logger.error("Vaadin app did not load")
        return False

    page.wait_for_timeout(3000)

    # Click on "3ème année" and verify the detail modal opens
    for attempt in range(1, MAX_RETRIES + 1):
        logger.info(f"Attempting to open detail view (attempt {attempt}/{MAX_RETRIES})...")

        if _click_formation(page):
            if _verify_detail_view(page):
                logger.info("Detail notes view confirmed open!")
                return True
            else:
                logger.warning(f"Detail view did not open on attempt {attempt}")
                _dismiss_dialogs(page)
                if attempt < MAX_RETRIES:
                    page.goto(MDW_NOTES_URL, wait_until="domcontentloaded", timeout=30000)
                    page.wait_for_timeout(3000)
        else:
            logger.warning(f"Could not click formation on attempt {attempt}")

    logger.error("Failed to open detail notes view after all retries")
    return False


def _click_formation(page: Page) -> bool:
    """Click on the correct formation to open the detail notes view."""
    page.wait_for_timeout(2000)

    selectors_to_try = [
        "text=3ème année",
        "text=Ingénieur Télécom",
        "text=3A",
        "text=APP",
    ]

    for selector in selectors_to_try:
        try:
            element = page.locator(selector).first
            if element.is_visible(timeout=2000):
                logger.info(f"Found formation element: {selector}")
                element.click()
                page.wait_for_timeout(5000)
                return True
        except Exception:
            continue

    logger.warning("Could not find any formation element to click")
    return False


def _verify_detail_view(page: Page) -> bool:
    """Verify that the detail notes modal is actually open."""
    try:
        detail_header = page.locator("text=Détail des notes")
        if detail_header.is_visible(timeout=3000):
            return True
    except Exception:
        pass

    # Fallback: check for detail course codes (e.g. 9JEJ0N37)
    try:
        content = page.content()
        detail_code_pattern = re.compile(r'\b\d[A-Z]{2}J0N\d{2}\b')
        if detail_code_pattern.search(content):
            return True
    except Exception:
        pass

    return False


def _dismiss_dialogs(page: Page):
    """Try to close any dialogs that might be blocking."""
    try:
        for selector in ["text=Fermer", ".v-window-closebox"]:
            btn = page.locator(selector).first
            if btn.is_visible(timeout=1000):
                btn.click()
                page.wait_for_timeout(1000)
                return
    except Exception:
        pass


def _find_detail_table(page: Page):
    """
    Find the detail notes table by looking for the header row
    containing 'Code' and 'Libellé'.
    Vaadin renders header and body as SEPARATE <table> elements,
    so we find the header table, then grab data from the next table.
    Returns (header_texts, data_rows) or (None, None) if not found.
    """
    all_tables = page.query_selector_all("table")
    for i, table in enumerate(all_tables):
        rows = table.query_selector_all("tr")
        if not rows:
            continue
        # Check header row for 'Code' and 'Libellé'
        header_cells = rows[0].query_selector_all("td, th")
        header_texts = [c.inner_text().strip() for c in header_cells]
        if "Code" in header_texts and "Libellé" in header_texts:
            # If this table has data rows beyond the header, use them
            if len(rows) > 1:
                return header_texts, rows[1:]

            # Otherwise, Vaadin puts data in the NEXT table
            if i + 1 < len(all_tables):
                next_table = all_tables[i + 1]
                data_rows = next_table.query_selector_all("tr")
                if data_rows:
                    logger.info(f"Found header in table {i}, data in table {i+1} ({len(data_rows)} rows)")
                    return header_texts, data_rows

    return None, None


def extract_grades(page: Page) -> list[dict]:
    """
    Extract grades from the detail notes view.
    Dynamically detects column positions from the header row.
    """
    logger.info("Extracting grades from page...")
    page.wait_for_timeout(2000)

    page.screenshot(path="screenshots/grades_page.png", full_page=True)
    logger.info("Screenshot saved to screenshots/grades_page.png")

    # Find the correct table by matching header columns
    header_texts, data_rows = _find_detail_table(page)

    if header_texts is None or data_rows is None:
        logger.error("Could not find detail notes table (no table with 'Code'+'Libellé' header)")
        return []

    # Dynamically map column positions from header
    col_map = {}
    for i, h in enumerate(header_texts):
        h_lower = h.lower().strip()
        if h_lower == "code":
            col_map["code"] = i
        elif h_lower == "libellé" or h_lower == "libelle":
            col_map["label"] = i
        elif h_lower == "session 1" and "session1" not in col_map:
            col_map["session1"] = i
        elif h_lower == "résultat" or h_lower == "resultat":
            if "result1" not in col_map:
                col_map["result1"] = i
            else:
                col_map["result2"] = i
        elif h_lower == "session 2":
            col_map["session2"] = i
        elif h_lower == "rang":
            col_map["rank"] = i

    logger.info(f"Header: {header_texts}")
    logger.info(f"Column mapping: {col_map}")

    grades = []
    for row in data_rows:
        cells = row.query_selector_all("td")
        if len(cells) < 3:
            continue

        texts = [c.inner_text().strip() for c in cells]
        if not any(t for t in texts):
            continue

        def get_col(name):
            idx = col_map.get(name)
            if idx is not None and idx < len(texts):
                return texts[idx]
            return ""

        code = get_col("code")
        label = get_col("label")
        session1 = get_col("session1")
        result1 = get_col("result1")
        session2 = get_col("session2")
        result2 = get_col("result2")
        rank = get_col("rank")

        # Skip non-detail rows (summary with slashes like 9JINJ0/502)
        if not _is_detail_row(code):
            continue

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

    if not grades:
        logger.error("No detail rows extracted! Returning empty to avoid false alerts.")
        return []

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
    match = re.match(r'^(\d{1,2}(?:[.,]\d{1,2})?)$', text.strip())
    if match:
        return match.group(1).replace(',', '.')
    return ""


def _is_detail_row(code: str) -> bool:
    """Check if a code belongs to the detail view (not the summary)."""
    if not code:
        return False
    if "/" in code:
        return False
    if re.match(r'^\d{4}/', code):
        return False
    if re.match(r'^\d+[A-Z]', code):
        return True
    return False


def scrape_grades(page: Page, username: str, password: str) -> list[dict] | None:
    """Full scraping pipeline: login → navigate → extract."""
    if not login_cas(page, username, password):
        return None

    if not navigate_to_notes(page):
        return None

    return extract_grades(page)
