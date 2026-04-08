# Klaus — System Memory
*Written by Claude (Sonnet 4.6), April 6 2026. For the next Claude Code instance assigned to repair or extend Klaus.*

---

## What Klaus Is

Klaus is a Telegram bot that lets the owner vibe code from their phone by relaying messages to a Claude Code CLI session running on a Linux server (Ubuntu, kernel 6.8). It was built by André.

**Flow:**
```
Telegram message
  → bot.py (Python, running as root)
    → asyncio subprocess: sudo -u claudebot --preserve-env=HOME /root/.local/bin/claude
        --print --verbose --output-format stream-json --dangerously-skip-permissions [prompt]
      → parses stream-json stdout
    → sends response back to Telegram
```

---

## Directory Layout

```
/home/klaus/              ← main bot directory (OS user is still "claudebot", folder renamed)
  bot.py                  ← Telegram bot, auth guard, command handlers, typing indicator
  runner.py               ← asyncio subprocess wrapper, stream-json parser
  session.py              ← persists cwd + session_id per Telegram chat in sessions.json
  sessions.json           ← live session state (chat_id → cwd + session_id)
  formatting.py           ← Telegram message formatting helpers
  ask.js                  ← alternative Node SDK runner (not wired in, experimental)
  .env                    ← TELEGRAM_TOKEN, ALLOWED_USER_ID, SKIP_PERMISSIONS
  venv/                   ← Python virtualenv (run bot with: venv/bin/python3 bot.py)
  requirements.txt        ← Python deps
  node_modules/           ← Node deps (for ask.js)
  .claude/                ← claudebot user's Claude Code credentials & config
  "klaus doctor"/         ← you are here
```

---

## Key Design Decisions & Why

### Why `sudo -u claudebot`?
Claude Code 2.1.92 hardcodes a check: if `uid == 0` (root), it refuses `--dangerously-skip-permissions`. The bot runs as root, so we can't use that flag directly. `claudebot` is a non-root OS user created solely to bypass this restriction.

### Why `--preserve-env=HOME`?
`sudo` by default resets HOME to the target user's home (`/home/claudebot` per `/etc/passwd`). But the credentials and config live in `/home/klaus/.claude/` (the renamed folder). Without `--preserve-env=HOME`, claude looks in `/home/claudebot/.claude/` which doesn't exist → silent exit code 0, 0 bytes output.

### Why strip `ANTHROPIC_API_KEY`?
The server has an old `ANTHROPIC_API_KEY` env var with no credits. Claude Code prioritizes it over OAuth. Runner strips it so Claude falls back to OAuth credentials.

### Why `HOME=/home/klaus`?
`/home/claudebot` was renamed to `/home/klaus`. The OS user is still named `claudebot` (changing the OS username is more disruptive). All Claude config and credentials are under `/home/klaus/.claude/`.

---

## Credentials

- Claude Code authenticates via Claude.ai Pro OAuth (not API key).
- Root's credentials: `/root/.claude/.credentials.json`
- Claudebot's credentials: `/home/klaus/.claude/.credentials.json` (copied from root's)
- These tokens **expire**. When they do, re-copy:
  ```bash
  cp /root/.claude/.credentials.json /home/klaus/.claude/.credentials.json
  chown claudebot:claudebot /home/klaus/.claude/.credentials.json
  ```

---

## Telegram Bot Commands

| Command | Effect |
|---|---|
| `/start` | Show current cwd + session ID |
| `/status` | Same as start |
| `/cd <path>` | Change working directory |
| `/reset` | Clear session (fresh conversation) |
| `/run <prompt>` | Multiline-friendly prompt |
| Any text | Goes straight to Claude Code |

Only `ALLOWED_USER_ID` (set in `.env`) can interact with the bot.

---

## Most Likely Future Problems & Fixes

### 1. "No output." / Exit code 0, 0 bytes stdout+stderr
**Cause:** OAuth token expired, or HOME is wrong so credentials aren't found.
**Fix:**
```bash
cp /root/.claude/.credentials.json /home/klaus/.claude/.credentials.json
chown claudebot:claudebot /home/klaus/.claude/.credentials.json
```
Then `/reset` on Telegram.

### 2. "Error: `claude` CLI not found"
**Cause A:** The cwd in `sessions.json` points to a directory that doesn't exist. `asyncio.create_subprocess_exec` throws `FileNotFoundError` on a bad cwd, which the runner misidentifies as a missing binary.
**Fix:** Clear sessions: `echo '{}' > /home/klaus/sessions.json`

**Cause B:** Binary actually moved. Check: `ls /root/.local/bin/claude`

### 3. "Permission denied" running claude as claudebot
**Cause:** `/root/.local/` permissions were loosened before but may get reset.
**Fix:**
```bash
chmod o+x /root /root/.local /root/.local/bin /root/.local/share
chmod o+x /root/.local/bin/claude
```

### 4. "Failed to authenticate. API Error: 401"
**Cause:** OAuth token expired (different from missing — token exists but is invalid).
**Fix:** Same as #1 (re-copy credentials). If root's credentials are also expired, run `claude` interactively as root to re-authenticate, then re-copy.

### 5. Bot sends the message but Claude edits wrong files
**Cause:** Session cwd is set to the wrong directory.
**Fix:** Send `/cd /path/to/your/project` on Telegram, or `/reset` to start fresh.

### 6. Stale session causing confusion
**Cause:** `sessions.json` has an old `session_id` that no longer exists in Claude's session store.
**Fix:** Send `/reset` on Telegram, or: `echo '{}' > /home/klaus/sessions.json`

### 7. Bot not starting — `ModuleNotFoundError`
**Cause:** Running with system python3 instead of venv.
**Fix:** Always start with:
```bash
cd /home/klaus && venv/bin/python3 bot.py
```

### 8. Bot dies silently after running for days
**Cause:** Likely OAuth token expiry or a network hiccup.
**Recommendation:** Set up a systemd service with auto-restart:
```ini
[Service]
WorkingDirectory=/home/klaus
ExecStart=/home/klaus/venv/bin/python3 bot.py
Restart=always
RestartSec=10
```

---

## sudoers Entry (must exist)
```
root ALL=(claudebot) NOPASSWD: ALL
```
Check with: `sudo -l | grep claudebot`

---

*Klaus was named by André. The folder "claudebot" was the OS user's home, renamed to "klaus" for clarity. The OS user remains "claudebot" — don't confuse the two.*
