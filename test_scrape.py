"""
Simple test script to debug grade extraction.
Logs in, navigates, and dumps everything it finds on the page.
"""

import os
import json
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

load_dotenv()

USERNAME = os.getenv("MDW_USERNAME")
PASSWORD = os.getenv("MDW_PASSWORD")


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})

        # 1. Login CAS
        print("🔐 Login CAS...")
        page.goto("https://mdw.univ-lorraine.fr/", wait_until="networkidle", timeout=30000)
        page.fill("#username", USERNAME)
        page.fill("#password", PASSWORD)
        page.click("#submitBtn")
        page.wait_for_url("**/mdw.univ-lorraine.fr/**", timeout=15000)
        print("✅ Login OK")

        # 2. Go to notes view
        print("\n📚 Navigation vers notesView...")
        page.goto("https://mdw.univ-lorraine.fr/#!notesView", wait_until="networkidle", timeout=30000)
        page.wait_for_timeout(5000)
        page.screenshot(path="screenshots/test_1_before_click.png", full_page=True)
        print("📸 Screenshot: test_1_before_click.png")

        # 3. Dump all visible text before clicking
        print("\n--- PAGE CONTENT BEFORE CLICK ---")
        all_tables = page.query_selector_all("table")
        print(f"Tables found: {len(all_tables)}")
        for i, table in enumerate(all_tables):
            rows = table.query_selector_all("tr")
            print(f"\n📋 Table {i} ({len(rows)} rows):")
            for j, row in enumerate(rows):
                cells = row.query_selector_all("td, th")
                texts = [c.inner_text().strip() for c in cells]
                if any(t for t in texts):
                    print(f"  Row {j}: {texts}")

        # 4. Click on 3ème année
        print("\n🖱️ Clicking on 3ème année...")
        clicked = False
        for selector in ["text=3ème année", "text=Ingénieur Télécom", "text=APP"]:
            try:
                el = page.locator(selector).first
                if el.is_visible(timeout=2000):
                    print(f"  Found: {selector}")
                    el.click()
                    clicked = True
                    break
            except Exception:
                continue

        if not clicked:
            print("❌ Could not find element to click!")
            browser.close()
            return

        page.wait_for_timeout(5000)
        page.screenshot(path="screenshots/test_2_after_click.png", full_page=True)
        print("📸 Screenshot: test_2_after_click.png")

        # 5. Check if "Détail des notes" is visible
        try:
            detail = page.locator("text=Détail des notes")
            if detail.is_visible(timeout=3000):
                print("✅ 'Détail des notes' modal is OPEN")
            else:
                print("❌ 'Détail des notes' NOT visible")
        except Exception:
            print("❌ 'Détail des notes' NOT found")

        # 6. Dump all tables after click
        print("\n--- PAGE CONTENT AFTER CLICK ---")
        all_tables = page.query_selector_all("table")
        print(f"Tables found: {len(all_tables)}")

        all_grades = []
        for i, table in enumerate(all_tables):
            rows = table.query_selector_all("tr")
            print(f"\n📋 Table {i} ({len(rows)} rows):")
            for j, row in enumerate(rows):
                cells = row.query_selector_all("td, th")
                texts = [c.inner_text().strip() for c in cells]
                if any(t for t in texts):
                    print(f"  Row {j}: {texts}")
                    all_grades.append({"table": i, "row": j, "cells": texts})

        # 7. Save raw dump
        with open("data/test_dump.json", "w", encoding="utf-8") as f:
            json.dump(all_grades, f, ensure_ascii=False, indent=2)
        print(f"\n💾 Raw dump saved to data/test_dump.json ({len(all_grades)} rows)")

        browser.close()
        print("\n✅ Done!")


if __name__ == "__main__":
    main()
