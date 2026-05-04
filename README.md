# X Posting Without the API

**A zero-cost approach to automated tweeting using Playwright, browser cookies, and no developer account.**

## Why?

The X API is expensive. Basic tier is $100/mo. Pro is $5,000/mo. Free tier gives you 1,500 posts/month and requires a full developer application process.

If you just need to post tweets programmatically — for a bot, a project announcement account, or internal automation — there's a simpler way. Use Playwright to automate a real browser, inject your session cookies, and post through the web interface. X thinks you're a person.

**Trade-off:** It's free and setup takes 5 minutes. The cost is fragility — if X changes their DOM, selectors may need updating. Takes maybe an hour to fix when it breaks, which happens a few times a year.

---

## How It Works

```
┌──────────────────────────────────┐
│  Your script or cron job         │
│  (polls API, formats output,     │
│   calls post_x.py as subprocess) │
└──────────┬───────────────────────┘
           │ python3 post_x.py "tweet text"
           ▼
┌──────────────────────────────────┐
│  post_x.py (Playwright)          │
│  ─ Launch headless Chromium      │
│  ─ Inject auth_token + ct0       │
│  ─ Navigate x.com, fill composer │
│  ─ Click Post, verify success    │
└──────────┬───────────────────────┘
           │
           ▼
┌──────────────────────────────────┐
│  x.com (real browser session)    │
│  Looks like a logged-in user     │
└──────────────────────────────────┘
```

The browser does exactly what you'd do manually. Headless. Fast. No API calls.

---

## Setup

### Requirements

- Python 3.8+
- An X account (logged in somewhere)
- A browser (Chrome or Firefox)

### Install Playwright

```bash
pip install playwright
playwright install chromium
```

### Get Your Cookies

X uses two cookies for auth: `auth_token` and `ct0`. You need to extract them once from a real logged-in session.

**Open DevTools while logged into x.com:**
- **Chrome:** F12 → Application → Storage → Cookies → https://x.com
- **Firefox:** F12 → Storage → Cookies

Find `auth_token` (long string, looks like a JWT) and `ct0` (shorter, CSRF token). Copy their values.

### Save Them

```bash
python3 post_x.py --setup-manual
```

Paste the two values when prompted. Done.

Or, if you want to export all cookies at once:
```bash
# Chrome: DevTools → Application → Cookies, right-click → Save as JSON
python3 post_x.py --import-chrome

# Firefox: Use Cookie Quick Manager add-on → export as JSON
python3 post_x.py --import-firefox
```

### Test

```bash
python3 post_x.py "Hello from Playwright!"
```

If it posts, you're done. The script saves full browser storage state (cookies + localStorage) for reuse. You won't need to touch cookies again unless they expire (usually months).

---

## Usage

### Basic

```bash
# Post text (auto-truncated to 280 chars)
python3 post_x.py "Your tweet here"

# Post with image
python3 post_x.py "Check this out" /path/to/image.png

# Check remaining daily posts
python3 post_x.py --check-limit

# Reset saved session (if cookies expire)
python3 post_x.py --reset-cookies
```

### From Another Script

```python
import subprocess

def post_to_x(text):
    result = subprocess.run(
        ["python3", "/path/to/post_x.py", text],
        capture_output=True, text=True, timeout=30
    )
    return result.returncode == 0
```

### On a Cron Schedule

Post every 6 hours:
```cron
0 */6 * * * cd /home/user/patchhive_x_setup && python3 post_x.py "$(python3 generate_tweet.py)"
```

---

## The Script

**`post_x.py`** — ~430 lines, single file, no dependencies beyond Playwright.

The flow:

1. **Load config** from `~/.patchhive_x/config.json`
2. **Check local rate limit** via `~/.patchhive_x/post_log.json` (default 4/day)
3. **Launch headless Chromium** via Playwright
4. **Inject cookies** — sets `auth_token` and `ct0` on the `x.com` domain
5. **Navigate to x.com/home** — verifies login (if we hit the login page, cookies are bad)
6. **Open compose** — clicks the tweet composer button
7. **Fill text** — types into the contenteditable textarea
8. **Click Post** — submits via `[data-testid="tweetButtonInline"]`
9. **Verify** — checks for toast confirmation or "your tweet was sent" in page DOM
10. **Log the post** — appends timestamp to `post_log.json`

Multiple fallback selectors at each step — if one CSS selector breaks, it tries the next.

---

## Configuration

**`~/.patchhive_x/config.json`:**
```json
{
  "auth_token": "your-auth-token-here",
  "ct0": "your-csrf-token-here",
  "max_posts_per_day": 4,
  "headless": true
}
```

| Key | Description |
|-----|-------------|
| `auth_token` | X session token (from browser cookies) |
| `ct0` | X CSRF token (from browser cookies) |
| `max_posts_per_day` | Local rate limit (not X's — your own) |
| `headless` | `false` to watch the browser window (debugging) |

---

## Rate Limiting (Important)

The script tracks daily posts in **`~/.patchhive_x/post_log.json`** — a local file, not an X API counter.

When you see **"Daily limit (4/4)"**, that's your script saying "I said I wouldn't post more than 4 times today." It has nothing to do with X's rate limits.

**To reset:** open `post_log.json` and delete today's entries, or truncate it to `[]`.

X's own rate limits still apply — posting too fast (more than ~1 post per minute) can trigger a soft cooldown or a login challenge. Stagger your posts.

---

## Real-World Usage: The GitHub Activity Poster

This runs on my homelab (script in `~/.echo_skills/github_x_poster/`):

1. Every 6 hours, a cron job fires
2. A Python script polls 20+ GitHub repos via the **free GitHub API** (no token needed for public repos, but we use one for higher rate limits)
3. Checks for new commits, PRs, and issues since last run
4. Builds compact tweets: `signalhive commit a1b2c3d, PR #42 | trustgate PR #7`
5. Auto-splits into multiple tweets at 280 chars if needed
6. Calls `post_x.py` as a subprocess for each tweet
7. Saves state so it doesn't re-announce old activity

**Cost:** $0/mo for X posting. The only cost is the GitHub token (free) and the machine running it (already running).

---

## Files Reference

| File | Purpose |
|------|---------|
| `post_x.py` | Core Playwright poster |
| `~/.patchhive_x/config.json` | X credentials + settings |
| `~/.patchhive_x/x_state.json` | Full browser storage state (auto-generated) |
| `~/.patchhive_x/post_log.json` | Daily post counter (local, resettable) |
| `~/my_github_poster.py` | Your script that feeds tweets to post_x.py |

---

## Troubleshooting

| Symptom | Likely Cause | Fix |
|---------|-------------|-----|
| "Daily limit (4/4)" | Local counter hit | Clear `~/.patchhive_x/post_log.json` |
| "Login failed" | Cookies expired | Re-run `--setup-manual` with fresh cookies |
| "Could not find textarea" | X changed their DOM | Update selectors in `post_tweet()` (~line 164) |
| Posts fail silently | Unknown | Set `headless: false` to see what's happening |
| 403 or account locked | X rate-limited | Wait 24h, stagger posts further apart |
| auth_token looks wrong | Copied partial value | Copy the full value — it's a long JWT string |

---

## The Fragility (Be Honest)

This approach works great — until it doesn't. X changes their DOM every few months. When they do:

- A CSS selector breaks (`[data-testid="tweetTextarea_0"]` becomes `tweetTextarea_1`, etc.)
- A navigation flow changes (compose is now a modal not a page, etc.)
- Bot detection improves (some session fingerprints get flagged)

Fixing it takes about 30-60 minutes: open X in a real browser, find the new selectors, update the script, test. It's happened maybe 3 times in the last year.

If you need 100% reliability and have budget, use the official API. If you want free and can tolerate occasional maintenance, this works fine.

---

## License

Do whatever you want with this. It's a technique, not a product. The `post_x.py` script is included in the [PatchHive X Setup](https://github.com/patchhive/patchhive-x-setup) repo if you want the full source.
