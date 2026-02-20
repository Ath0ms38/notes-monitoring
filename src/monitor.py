"""
Main monitoring script: orchestrates scraping, diffing, and notifications.
"""

import argparse
import logging
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

from src.scraper import scrape_grades
from src.storage import load_previous_grades, save_grades, find_new_grades
from src.notifier import send_discord_notification, send_test_notification

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


def load_config() -> dict:
    """Load configuration from .env file."""
    load_dotenv()

    config = {
        "username": os.getenv("MDW_USERNAME", ""),
        "password": os.getenv("MDW_PASSWORD", ""),
        "webhook_alert": os.getenv("WEBHOOK_ALERT_URL", ""),
        "webhook_detail": os.getenv("WEBHOOK_DETAIL_URL", ""),
        "check_interval": int(os.getenv("CHECK_INTERVAL_MINUTES", "10")),
    }

    if not config["username"] or not config["password"]:
        logger.error("MDW_USERNAME and MDW_PASSWORD must be set in .env")
        sys.exit(1)

    return config


def check_grades(config: dict) -> bool:
    """
    Run one check cycle: scrape → compare → notify.
    Returns True if new grades were found.
    """
    # Ensure screenshots directory exists
    Path("screenshots").mkdir(exist_ok=True)

    logger.info("=" * 50)
    logger.info("Starting grade check...")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1920, "height": 1080},
            user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        )
        page = context.new_page()

        try:
            # Scrape current grades
            current_grades = scrape_grades(page, config["username"], config["password"])

            if current_grades is None:
                logger.error("Failed to scrape grades")
                return False

            if not current_grades:
                logger.warning("No grades found on page (page may not have loaded correctly)")
                logger.info("Check screenshots/grades_page.png for debugging")
                return False

            # Load and compare
            previous_grades = load_previous_grades()
            new_grades = find_new_grades(current_grades, previous_grades)

            # Always save current state
            save_grades(current_grades)

            # Notify if new grades
            if new_grades:
                logger.info(f"🎉 {len(new_grades)} new grade(s) found!")
                send_discord_notification(config["webhook_alert"], config["webhook_detail"], new_grades)
                return True
            else:
                logger.info("No new grades")
                return False

        except Exception as e:
            logger.error(f"Error during grade check: {e}", exc_info=True)
            try:
                page.screenshot(path="screenshots/error.png", full_page=True)
                logger.info("Error screenshot saved to screenshots/error.png")
            except Exception:
                pass
            return False
        finally:
            context.close()
            browser.close()


def run_once(config: dict):
    """Run a single check and exit."""
    logger.info("Running single check...")
    found = check_grades(config)
    if found:
        logger.info("✅ New grades found and notification sent!")
    else:
        logger.info("✅ Check complete (no new grades)")


def run_loop(config: dict):
    """Run continuous monitoring loop."""
    interval = config["check_interval"]
    logger.info(f"Starting monitoring loop (every {interval} minutes)")
    logger.info("Press Ctrl+C to stop")

    while True:
        try:
            check_grades(config)
            logger.info(f"Next check in {interval} minutes...")
            time.sleep(interval * 60)
        except KeyboardInterrupt:
            logger.info("Monitoring stopped by user")
            break
        except Exception as e:
            logger.error(f"Unexpected error: {e}", exc_info=True)
            logger.info(f"Retrying in {interval} minutes...")
            time.sleep(interval * 60)


def main():
    parser = argparse.ArgumentParser(description="MDW Notes Monitoring")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run a single check and exit",
    )
    parser.add_argument(
        "--test-webhook",
        action="store_true",
        help="Send a test notification to the configured webhook",
    )
    args = parser.parse_args()

    config = load_config()

    if args.test_webhook:
        logger.info("Sending test webhook notification...")
        success = send_test_notification(config["webhook_alert"], config["webhook_detail"])
        if success:
            logger.info("✅ Test notification sent!")
        else:
            logger.error("❌ Test notification failed")
        return

    if args.once:
        run_once(config)
    else:
        run_loop(config)


if __name__ == "__main__":
    main()
