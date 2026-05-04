#!/usr/bin/env python3
"""
X Poster using Playwright - reliable, cookie-based, no API needed.
Uses storage state (cookies + localStorage) for robust login.
"""
import os
import sys
import json
import asyncio
from pathlib import Path
from datetime import datetime

try:
    from playwright.async_api import async_playwright
except ImportError:
    print("ERROR: playwright not installed. Run: pip install playwright && playwright install chromium")
    sys.exit(1)

# ── Configuration ────────────────────────────────────────────────────────────
CONFIG_DIR = Path.home() / ".patchhive_x"
CONFIG_FILE = CONFIG_DIR / "config.json"
STATE_FILE = CONFIG_DIR / "x_state.json"  # Playwright storage state (cookies + localStorage)

DEFAULT_CONFIG = {
    "auth_token": "",      # Required - from browser cookies
    "ct0": "",            # Required - CSRF token from browser cookies  
    "max_posts_per_day": 4,
    "headless": True
}

# ── Helpers ───────────────────────────────────────────────────────────────────
def load_config():
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE) as f:
            return json.load(f)
    else:
        with open(CONFIG_FILE, 'w') as f:
            json.dump(DEFAULT_CONFIG, f, indent=2)
        print(f"✅ Config created at {CONFIG_FILE}")
        print("⚠️  You need to fill in auth_token and ct0!")
        return DEFAULT_CONFIG.copy()

def count_posts_today():
    log_file = CONFIG_DIR / "post_log.json"
    if not log_file.exists():
        return 0
    today = datetime.now().strftime("%Y-%m-%d")
    try:
        with open(log_file) as f:
            logs = json.load(f)
        return sum(1 for ts in logs if ts.startswith(today))
    except:
        return 0

def log_post():
    log_file = CONFIG_DIR / "post_log.json"
    if not log_file.exists():
        logs = []
    else:
        with open(log_file) as f:
            logs = json.load(f)
    logs.append(datetime.now().isoformat())
    with open(log_file, 'w') as f:
        json.dump(logs[-100:], f)

# ── Core: Get storage state (cookies + localStorage) ──────────────────────────
async def get_storage_state(page, config):
    """Extract auth_token and ct0 from an already-logged-in browser session."""
    print("🔑 Extracting session cookies from browser...")
    
    # Get all cookies
    cookies = await page.context.cookies()
    cookie_dict = {c['name']: c['value'] for c in cookies}
    
    auth_token = cookie_dict.get('auth_token', '')
    ct0 = cookie_dict.get('ct0', '')
    
    if not auth_token or not ct0:
        raise Exception("❌ Could not find auth_token or ct0 in browser cookies")
    
    # Also grab localStorage items that X uses
    localStorage = await page.evaluate("() => JSON.stringify(Object.fromEntries(Object.entries(localStorage)))")
    
    state = {
        "cookies": cookies,
        "origins": [
            {
                "origin": "https://x.com",
                "localStorage": json.loads(localStorage) if localStorage else {}
            }
        ]
    }
    
    # Save to config for reuse
    config['auth_token'] = auth_token
    config['ct0'] = ct0
    with open(CONFIG_FILE, 'w') as f:
        json.dump(config, f, indent=2)
    
    with open(STATE_FILE, 'w') as f:
        json.dump(state, f, indent=2)
    
    print(f"✅ Saved auth_token (length {len(auth_token)}) and ct0")
    return state

async def ensure_logged_in(page, config):
    """Use saved auth_token/ct0 from config to authenticate."""
    print("🔐 Attempting login with saved cookies...")
    
    # Build minimal storage state from config cookies
    if config.get("auth_token") and config.get("ct0"):
        cookies = [
            {
                "name": "auth_token",
                "value": config["auth_token"],
                "domain": ".x.com",
                "path": "/",
                "httpOnly": True,
                "secure": True,
                "sameSite": "Lax"
            },
            {
                "name": "ct0",
                "value": config["ct0"],
                "domain": ".x.com",
                "path": "/",
                "httpOnly": False,
                "secure": True,
                "sameSite": "Lax"
            },
            {
                "name": "dnt",
                "value": "1",
                "domain": ".x.com",
                "path": "/"
            }
        ]
        
        # Set cookies on the context before navigating
        await page.context.add_cookies(cookies)
    
    # Navigate
    await page.goto("https://x.com/home", wait_until="domcontentloaded", timeout=20000)
    
    # Check where we landed
    current_url = page.url
    if "login" in current_url or "i/flow/login" in current_url:
        print("❌ Still on login page - cookies may be invalid")
        print("   Delete ~/.patchhive_x/config.json and re-run --setup-manual")
        raise Exception("Login failed - check auth_token and ct0")
    
    print("✅ Logged in successfully")
    
    # Save full state for next run (includes localStorage etc)
    try:
        state = await page.context.storage_state()
        with open(STATE_FILE, 'w') as f:
            json.dump(state, f, indent=2)
    except:
        pass

# ── Posting ────────────────────────────────────────────────────────────────────
async def post_tweet(page, text: str, media_path: str = None) -> bool:
    """Post a tweet, trying multiple selector strategies."""
    print(f"🐦 Posting: {text[:60]}...")
    
    # Wait for page to be ready
    await page.wait_for_timeout(2000)
    
    # Try to click compose button
    compose_selectors = [
        'a[href="/compose/tweet"]',
        '[data-testid="tweetButton"]',
        'a[aria-label="Post"]'
    ]
    clicked = False
    for sel in compose_selectors:
        try:
            await page.click(sel, timeout=3000)
            clicked = True
            break
        except:
            continue
    
    if not clicked:
        print("⚠️  Could not open composer, trying direct textarea")
    
    await page.wait_for_timeout(1000)
    
    # Find and fill textarea
    textarea_selectors = [
        '[data-testid="tweetTextarea_0"]',
        '[data-testid="tweetTextarea"]',
        'div[contenteditable="true"][role="textbox"]',
        'div[data-contents] div[contenteditable="true"]'
    ]
    
    filled = False
    for sel in textarea_selectors:
        try:
            el = page.locator(sel).first
            await el.click()
            await page.wait_for_timeout(200)
            await el.fill(text[:280])
            filled = True
            break
        except:
            continue
    
    if not filled:
        print("❌ Could not find textarea")
        return False
    
    # Attach media if needed
    if media_path and os.path.exists(media_path):
        print(f"📎 Attaching: {media_path}")
        try:
            await page.set_input_files('input[type="file"]', media_path)
            await page.wait_for_timeout(2000)
        except:
            print("⚠️  Could not attach media")
    
    # Click Post button
    post_selectors = [
        '[data-testid="tweetButtonInline"]',
        '[data-testid="tweetButton"]',
        'button:has-text("Post")',
        'div[role="button"]:has-text("Post")'
    ]
    
    for sel in post_selectors:
        try:
            await page.click(sel, timeout=3000)
            break
        except:
            continue
    else:
        # Fallback: Enter key
        await page.keyboard.press('Enter')
    
    # Verify
    await page.wait_for_timeout(3000)
    
    # Check for confirmation
    try:
        toast = await page.query_selector('[data-testid="toast"]')
        if toast:
            print("✅ Posted!")
            return True
    except:
        pass
    
    # Check page content
    content = await page.content()
    if any(word in content.lower() for word in ["your tweet", "was sent", "posted"]):
        print("✅ Posted (detected in page)")
        return True
    
    print("❌ No confirmation found")
    return False

# ── Main ───────────────────────────────────────────────────────────────────────
async def post_short(text: str, media_path: str = None) -> bool:
    config = load_config()
    
    # Rate limit
    posts_today = count_posts_today()
    if posts_today >= config["max_posts_per_day"]:
        print(f"❌ Daily limit ({posts_today}/{config['max_posts_per_day']})")
        return False
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=config["headless"])
        context = await browser.new_context()
        page = await context.new_page()
        
        try:
            await ensure_logged_in(page, config)
            success = await post_tweet(page, text, media_path)
            if success:
                log_post()
            return success
        finally:
            await browser.close()

# ── CLI ─────────────────────────────────────────────────────────────────────────
if sys.argv[1] == "--import-chrome":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--cookies", default=str(CONFIG_DIR / "cookies_chrome.json"))
    args = parser.parse_args(sys.argv[2:])
    
    if not os.path.exists(args.cookies):
        print(f"❌ File not found: {args.cookies}")
        print("Export cookies from Chrome DevTools → Application → Cookies → https://x.com")
        print("Save as JSON array, then run this command again.")
        sys.exit(1)
    
    with open(args.cookies) as f:
        chrome_cookies = json.load(f)
    
    # Convert Chrome cookies to Playwright format
    pw_cookies = []
    for c in chrome_cookies:
        pw_cookies.append({
            "name": c.get("name"),
            "value": c.get("value"),
            "domain": c.get("domain", ".x.com"),
            "path": c.get("path", "/"),
            "httpOnly": c.get("httpOnly", False),
            "secure": c.get("secure", True),
            "sameSite": c.get("sameSite", "Lax")
        })
    
    # Get localStorage (blank placeholder - will be filled on first login)
    state = {
        "cookies": pw_cookies,
        "origins": [{"origin": "https://x.com", "localStorage": {}}]
    }
    
    with open(STATE_FILE, 'w') as f:
        json.dump(state, f, indent=2)
    
    print(f"✅ Imported {len(pw_cookies)} cookies → {STATE_FILE}")
    print("Now test: python3 ~/patchhive_x_setup/post_x.py 'test'")
    sys.exit(0)


if sys.argv[1] == "--import-firefox":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--cookies", default=str(CONFIG_DIR / "cookies_firefox.json"))
    args = parser.parse_args(sys.argv[2:])
    
    if not os.path.exists(args.cookies):
        print(f"❌ File not found: {args.cookies}")
        print("\nFirefox cookie export steps:")
        print("1. Install add-on: 'Cookie Quick Manager' or 'Export Cookies'")
        print("2. Go to https://x.com while logged in")
        print("3. Use add-on to export cookies as JSON")
        print("4. Save to ~/.patchhive_x/cookies_firefox.json")
        sys.exit(1)
    
    with open(args.cookies) as f:
        fx_cookies = json.load(f)
    
    # Firefox cookies have different field names - normalize
    pw_cookies = []
    for c in fx_cookies:
        pw_cookies.append({
            "name": c.get("name", c.get("Name", "")),
            "value": c.get("value", c.get("Value", "")),
            "domain": c.get("domain", c.get("Domain", ".x.com")),
            "path": c.get("path", c.get("Path", "/")),
            "httpOnly": c.get("httpOnly", c.get("HttpOnly", False)),
            "secure": c.get("secure", c.get("Secure", True)),
            "sameSite": c.get("sameSite", c.get("SameSite", "Lax"))
        })
    
    state = {
        "cookies": pw_cookies,
        "origins": [{"origin": "https://x.com", "localStorage": {}}]
    }
    
    with open(STATE_FILE, 'w') as f:
        json.dump(state, f, indent=2)
    
    print(f"✅ Imported {len(pw_cookies)} Firefox cookies")
    print("Test: python3 ~/patchhive_x_setup/post_x.py 'test'")
    sys.exit(0)


if sys.argv[1] == "--setup-manual":
    print("📋 Manual Cookie Setup")
    print("=" * 40)
    print("\nIn Firefox (or Chrome), extract these two cookies from https://x.com:")
    print()
    print("1. auth_token  (very long string)")
    print("2. ct0          (CSRF token)")
    print()
    print("How to get them:")
    print("  F12 → Application (or Storage) → Cookies → https://x.com")
    print("  Find 'auth_token' → copy its 'Value'")
    print("  Find 'ct0' → copy its 'Value'")
    print()
    
    auth = input("Paste auth_token: ").strip()
    ct0 = input("Paste ct0: ").strip()
    
    if auth and ct0:
        cfg = load_config()
        cfg['auth_token'] = auth
        cfg['ct0'] = ct0
        with open(CONFIG_FILE, 'w') as f:
            json.dump(cfg, f, indent=2)
        print("✅ Saved to ~/.patchhive_x/config.json")
        print("\nTest: python3 ~/patchhive_x_setup/post_x.py 'test'")
    else:
        print("❌ Both values required")
    sys.exit(0)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python3 post_x.py 'tweet text' [image_path]")
        print("  python3 post_x.py --check-limit")
        print("  python3 post_x.py --reset-cookies   # Clear saved session")
        sys.exit(1)
    
    if sys.argv[1] == "--check-limit":
        c = count_posts_today()
        cfg = load_config()
        print(f"📊 Today: {c}/{cfg['max_posts_per_day']} posts")
        sys.exit(0)
    
    if sys.argv[1] == "--reset-cookies":
        import shutil
        if STATE_FILE.exists():
            STATE_FILE.unlink()
            print("✅ Cleared saved session")
        sys.exit(0)
    
    text = sys.argv[1]
    media = sys.argv[2] if len(sys.argv) > 2 else None
    
    success = asyncio.run(post_short(text, media))
    sys.exit(0 if success else 1)
