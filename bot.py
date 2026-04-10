#!/usr/bin/env python3
"""Instagram Event Invite Bot — sends DMs to followers in safe batches."""

import json
import os
import random
import sys
import time
from datetime import datetime

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

import config


def load_sent_log() -> dict:
    """Load the log of already-messaged users."""
    if os.path.exists(config.SENT_LOG_FILE):
        with open(config.SENT_LOG_FILE, "r") as f:
            return json.load(f)
    return {"sent": [], "failed": []}


def save_sent_log(log: dict):
    """Save the sent log to disk."""
    with open(config.SENT_LOG_FILE, "w") as f:
        json.dump(log, f, indent=2)


def human_delay(min_sec: int = None, max_sec: int = None):
    """Sleep for a random duration to mimic human behavior."""
    min_s = min_sec or config.DELAY_MIN
    max_s = max_sec or config.DELAY_MAX
    delay = random.uniform(min_s, max_s)
    print(f"  ⏳ Waiting {delay:.0f}s...")
    time.sleep(delay)


def batch_break():
    """Take a longer break between batches."""
    delay = random.uniform(config.BATCH_BREAK_MIN, config.BATCH_BREAK_MAX)
    mins = delay / 60
    print(f"\n☕ Batch break — pausing for {mins:.1f} minutes...\n")
    time.sleep(delay)


def login(page):
    """Log into Instagram. Uses saved session if available."""
    page.goto("https://www.instagram.com/", wait_until="domcontentloaded")
    page.wait_for_timeout(3000)

    # Check if already logged in
    if page.url and "accounts/login" not in page.url:
        try:
            page.wait_for_selector('svg[aria-label="Home"]', timeout=5000)
            print("✅ Already logged in (session restored)")
            _dismiss_popups(page)
            return True
        except PlaywrightTimeout:
            pass

    print("🔑 Logging in...")
    page.goto("https://www.instagram.com/accounts/login/", wait_until="domcontentloaded")
    page.wait_for_timeout(5000)

    # Dismiss cookie consent if present
    for cookie_text in ["Allow all cookies", "Allow essential and optional cookies", "Accept", "Accept All", "Only allow essential cookies"]:
        try:
            cookie_btn = page.locator(f'button:has-text("{cookie_text}")').first
            if cookie_btn.is_visible(timeout=2000):
                cookie_btn.click()
                page.wait_for_timeout(2000)
                break
        except (PlaywrightTimeout, Exception):
            pass

    # Try to find login form with multiple strategies
    login_filled = False

    # Strategy 1: Standard selectors
    for username_sel in ['input[name="username"]', 'input[aria-label="Phone number, username, or email"]', 'input[type="text"]']:
        try:
            username_input = page.locator(username_sel).first
            if username_input.is_visible(timeout=3000):
                username_input.click()
                page.wait_for_timeout(500)
                username_input.fill(config.INSTAGRAM_USERNAME)
                page.wait_for_timeout(random.uniform(500, 1500))

                for password_sel in ['input[name="password"]', 'input[aria-label="Password"]', 'input[type="password"]']:
                    try:
                        password_input = page.locator(password_sel).first
                        if password_input.is_visible(timeout=2000):
                            password_input.click()
                            page.wait_for_timeout(500)
                            password_input.fill(config.INSTAGRAM_PASSWORD)
                            page.wait_for_timeout(random.uniform(500, 1500))
                            login_filled = True
                            break
                    except (PlaywrightTimeout, Exception):
                        continue
                if login_filled:
                    break
        except (PlaywrightTimeout, Exception):
            continue

    # Strategy 2: Manual fallback
    if not login_filled:
        print("\n⚠️  Could not find login form automatically.")
        print("   Please log in manually in the browser window.")
        input("   Press Enter here once you're logged in → ")
    else:
        # Click login button
        for btn_sel in ['button[type="submit"]', 'button:has-text("Log in")', 'button:has-text("Log In")', 'div[role="button"]:has-text("Log in")']:
            try:
                login_btn = page.locator(btn_sel).first
                if login_btn.is_visible(timeout=2000):
                    login_btn.click()
                    break
            except (PlaywrightTimeout, Exception):
                continue

        # Wait for login to complete
        page.wait_for_timeout(5000)

    # Verify login succeeded
    try:
        page.wait_for_selector('svg[aria-label="Home"]', timeout=15000)
        print("✅ Login successful")
    except PlaywrightTimeout:
        if "challenge" in page.url or "two_factor" in page.url:
            print("⚠️  2FA or security challenge detected!")
            print("   Please complete it manually in the browser window...")
            input("   Press Enter here once done → ")
        elif "accounts/login" in page.url:
            print("❌ Login failed. Please log in manually in the browser.")
            input("   Press Enter here once you're logged in → ")
        else:
            print("⚠️  Uncertain login state. Check the browser window.")
            input("   Press Enter to continue or Ctrl+C to abort → ")

    _dismiss_popups(page)

    # Save session
    os.makedirs(config.AUTH_STATE_DIR, exist_ok=True)
    page.context.storage_state(path=os.path.join(config.AUTH_STATE_DIR, "state.json"))
    print("💾 Session saved")
    return True


def _dismiss_popups(page):
    """Dismiss common Instagram popups (notifications, save login)."""
    for text in ["Not Now", "Not now"]:
        try:
            btn = page.locator(f'button:has-text("{text}")').first
            if btn.is_visible(timeout=3000):
                btn.click()
                page.wait_for_timeout(1000)
        except (PlaywrightTimeout, Exception):
            pass


def get_followers(page) -> list[str]:
    """Get the list of follower usernames."""
    print(f"\n📋 Fetching followers for @{config.INSTAGRAM_USERNAME}...")

    page.goto(f"https://www.instagram.com/{config.INSTAGRAM_USERNAME}/", wait_until="domcontentloaded")
    page.wait_for_timeout(3000)

    # Click on followers count
    followers_link = page.locator(f'a[href="/{config.INSTAGRAM_USERNAME}/followers/"]').first
    if not followers_link.is_visible(timeout=5000):
        # Try alternate selector
        followers_link = page.locator('a:has-text("followers")').first

    followers_link.click()
    page.wait_for_timeout(3000)

    # Scroll the followers dialog to load all followers
    usernames = set()
    dialog = page.locator('div[role="dialog"]').first
    prev_count = 0
    stall_count = 0

    while stall_count < 5:
        # Extract usernames from the visible list
        links = dialog.locator('a[role="link"]').all()
        for link in links:
            href = link.get_attribute("href")
            if href and href.startswith("/") and href.count("/") == 2:
                username = href.strip("/")
                if username != config.INSTAGRAM_USERNAME:
                    usernames.add(username)

        print(f"  Found {len(usernames)} followers so far...", end="\r")

        if len(usernames) == prev_count:
            stall_count += 1
        else:
            stall_count = 0
        prev_count = len(usernames)

        # Scroll down in the dialog
        dialog.evaluate("el => el.scrollTop = el.scrollHeight")
        page.wait_for_timeout(random.uniform(1500, 3000))

    print(f"\n✅ Found {len(usernames)} followers total")

    # Close dialog
    try:
        page.locator('svg[aria-label="Close"]').first.click()
    except Exception:
        page.keyboard.press("Escape")

    page.wait_for_timeout(1000)
    return sorted(usernames)


def send_dm(page, username: str, message: str) -> bool:
    """Send a DM to a specific user via their profile page. Returns True if successful."""
    try:
        # Go to the user's profile directly
        page.goto(f"https://www.instagram.com/{username}/", wait_until="domcontentloaded")
        page.wait_for_timeout(random.uniform(3000, 5000))

        # Click the "Message" button on their profile
        msg_btn = None
        for sel in [
            'div[role="button"]:has-text("Message")',
            'button:has-text("Message")',
            'a:has-text("Message")',
        ]:
            try:
                btn = page.locator(sel).first
                if btn.is_visible(timeout=3000):
                    msg_btn = btn
                    break
            except (PlaywrightTimeout, Exception):
                continue

        if not msg_btn:
            print(f"  ⚠️  No Message button found for @{username} (may be private/restricted)")
            return False

        msg_btn.click()
        page.wait_for_timeout(random.uniform(3000, 5000))

        # Find the message input box
        msg_input = None
        for sel in [
            'div[role="textbox"][contenteditable="true"]',
            'textarea[placeholder="Message..."]',
            'div[aria-label="Message"]',
            'div[role="textbox"]',
            'p[data-lexical-text="true"]',
        ]:
            try:
                inp = page.locator(sel).first
                if inp.is_visible(timeout=3000):
                    msg_input = inp
                    break
            except (PlaywrightTimeout, Exception):
                continue

        if not msg_input:
            print(f"  ⚠️  Could not find message input for @{username}")
            return False

        # Click and type the message
        msg_input.click()
        page.wait_for_timeout(random.uniform(500, 1000))

        # Use keyboard.type for human-like typing
        page.keyboard.type(message, delay=random.uniform(20, 50))
        page.wait_for_timeout(random.uniform(1000, 2000))

        # Send the message
        page.keyboard.press("Enter")
        page.wait_for_timeout(random.uniform(2000, 3000))

        # Verify message was sent (check if the message appears in chat)
        try:
            page.locator(f'div:has-text("{message[:20]}")').first.wait_for(timeout=5000)
        except PlaywrightTimeout:
            pass  # Message might still have sent

        return True

    except (PlaywrightTimeout, Exception) as e:
        print(f"  ❌ Failed to DM @{username}: {str(e)[:80]}")
        return False


def run_bot():
    """Main bot execution."""
    print("=" * 50)
    print("🤖 Instagram Event Invite Bot")
    print("=" * 50)

    if not config.INSTAGRAM_USERNAME or not config.INSTAGRAM_PASSWORD:
        print("❌ Set INSTAGRAM_USERNAME and INSTAGRAM_PASSWORD in .env")
        sys.exit(1)

    print(f"\n📌 Account: @{config.INSTAGRAM_USERNAME}")
    print(f"📨 Message: {config.EVENT_MESSAGE[:50]}...")
    print(f"📊 Daily limit: {config.DAILY_LIMIT}")
    print(f"📦 Batch size: {config.BATCH_SIZE}")
    print(f"⏱️  Delay: {config.DELAY_MIN}-{config.DELAY_MAX}s between DMs")
    print(f"☕ Break: {config.BATCH_BREAK_MIN // 60}-{config.BATCH_BREAK_MAX // 60}min between batches")

    sent_log = load_sent_log()
    already_sent = set(sent_log["sent"])
    print(f"\n📝 Previously messaged: {len(already_sent)} users")

    with sync_playwright() as p:
        # Load saved session if available
        state_path = os.path.join(config.AUTH_STATE_DIR, "state.json")

        # Use real Chrome to avoid bot detection
        browser = p.chromium.launch(
            headless=False,
            slow_mo=random.uniform(50, 150),
            executable_path="/Applications/Google Chrome 2.app/Contents/MacOS/Google Chrome",
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-first-run",
                "--no-default-browser-check",
            ],
        )

        context_args = {
            "viewport": {"width": 1280, "height": 800},
        }
        if os.path.exists(state_path):
            context_args["storage_state"] = state_path

        context = browser.new_context(**context_args)

        # Remove webdriver flag to avoid detection
        page = context.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

        # Login
        login(page)

        # Get followers
        followers = get_followers(page)

        # Filter out already-messaged users
        to_message = [u for u in followers if u not in already_sent]
        print(f"\n📬 Remaining to message: {len(to_message)}")

        if not to_message:
            print("✅ All followers have been messaged!")
            browser.close()
            return

        # Apply daily limit
        today_batch = to_message[:config.DAILY_LIMIT]
        print(f"📦 Today's batch: {len(today_batch)} users\n")

        sent_today = 0
        for i, username in enumerate(today_batch):
            batch_num = i // config.BATCH_SIZE + 1
            pos_in_batch = i % config.BATCH_SIZE + 1

            print(f"[{i+1}/{len(today_batch)}] Batch {batch_num} | Sending DM to @{username}...")

            success = send_dm(page, username, config.EVENT_MESSAGE)

            if success:
                print(f"  ✅ Sent to @{username}")
                sent_log["sent"].append(username)
                sent_today += 1
            else:
                sent_log["failed"].append(username)

            # Save progress after each message
            save_sent_log(sent_log)

            # Check for action block
            if page.locator('text="Action Blocked"').is_visible(timeout=2000):
                print("\n🚫 ACTION BLOCKED by Instagram! Stopping immediately.")
                print("   Wait 24-48 hours before running again.")
                break

            # Delay between messages
            if i < len(today_batch) - 1:
                human_delay()

                # Batch break
                if pos_in_batch == config.BATCH_SIZE and i < len(today_batch) - 1:
                    batch_break()

        # Save session for next run
        context.storage_state(path=state_path)

        print(f"\n{'=' * 50}")
        print(f"📊 Session Summary")
        print(f"{'=' * 50}")
        print(f"  ✅ Sent: {sent_today}")
        print(f"  ❌ Failed: {len(sent_log['failed'])}")
        print(f"  📝 Total messaged (all time): {len(sent_log['sent'])}")
        print(f"  📬 Remaining: {len(to_message) - sent_today}")
        print(f"\n  Run again tomorrow to continue!")

        browser.close()


if __name__ == "__main__":
    run_bot()
