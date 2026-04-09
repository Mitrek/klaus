import asyncio
import json
import logging
import os
from pathlib import Path

from aiohttp import web
from dotenv import load_dotenv
from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from formatting import send_response
from runner import kill_session, run_claude
from session import clear_session, get_session, update_session

load_dotenv()

TOKEN = os.environ["TELEGRAM_TOKEN"]
ALLOWED_USER_ID = int(os.environ["ALLOWED_USER_ID"])
SKIP_PERMISSIONS = os.getenv("SKIP_PERMISSIONS", "true").lower() == "true"
KLAUS_API_TOKEN = os.environ["KLAUS_API_TOKEN"]

WEB_CHAT_ID = 0  # fixed session key for webapp requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

CONV_LOG = Path(__file__).parent / "conversation_log.json"


def _read_conv_log() -> list:
    try:
        return json.loads(CONV_LOG.read_text())
    except Exception:
        return []


def _write_conv_log(entries: list):
    CONV_LOG.write_text(json.dumps(entries, ensure_ascii=False, indent=2))


def _append_conv_log(prompt: str, response: str):
    entries = _read_conv_log()
    entries.append({"prompt": prompt, "response": response})
    _write_conv_log(entries)


def _clear_conv_log():
    _write_conv_log([])


# Clear session and log on startup — bot restarted means session is gone
clear_session(WEB_CHAT_ID)
_clear_conv_log()


# ── auth guard ────────────────────────────────────────────────────────────────

def guard(func):
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        uid = update.effective_user.id
        if uid != ALLOWED_USER_ID:
            log.warning("Blocked user %d (expected %d)", uid, ALLOWED_USER_ID)
            return
        return await func(update, context)
    wrapper.__name__ = func.__name__
    return wrapper


# ── typing indicator ──────────────────────────────────────────────────────────

async def _keep_typing(context: ContextTypes.DEFAULT_TYPE, chat_id: int, stop: asyncio.Event):
    while not stop.is_set():
        await context.bot.send_chat_action(chat_id, ChatAction.TYPING)
        try:
            await asyncio.wait_for(asyncio.shield(stop.wait()), timeout=4)
        except asyncio.TimeoutError:
            pass


# ── core: send prompt to claude, stream back ──────────────────────────────────

async def _ask_claude(update: Update, context: ContextTypes.DEFAULT_TYPE, prompt: str):
    chat_id = update.effective_chat.id
    session = get_session(chat_id)

    stop = asyncio.Event()
    typing_task = asyncio.create_task(_keep_typing(context, chat_id, stop))

    try:
        output, new_session_id = await run_claude(
            prompt,
            cwd=session["cwd"],
            session_id=session.get("session_id"),
        )
    except Exception as e:
        output, new_session_id = f"Unexpected error: {e}", None
    finally:
        stop.set()
        typing_task.cancel()

    if new_session_id:
        update_session(chat_id, session_id=new_session_id)

    await send_response(update, output)


# ── command handlers ──────────────────────────────────────────────────────────

@guard
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    s = get_session(update.effective_chat.id)
    await update.message.reply_text(
        "Claude Code bot ready.\n"
        f"Cwd:     {s['cwd']}\n"
        f"Session: {s['session_id'] or 'none'}\n\n"
        "Send any message to chat with Claude Code.\n"
        "Type /help for commands."
    )


@guard
async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    s = get_session(update.effective_chat.id)
    await update.message.reply_text(
        f"Cwd:     {s['cwd']}\n"
        f"Session: {s['session_id'] or 'none'}"
    )


@guard
async def cmd_cd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /cd <path>")
        return
    raw = " ".join(context.args)
    path = Path(raw).expanduser().resolve()
    if not path.is_dir():
        await update.message.reply_text(f"Not a directory: {path}")
        return
    old = get_session(update.effective_chat.id)["cwd"]
    kill_session(old)
    update_session(update.effective_chat.id, cwd=str(path))
    await update.message.reply_text(f"Cwd: {path}")


@guard
async def cmd_reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    s = get_session(update.effective_chat.id)
    kill_session(s["cwd"])
    clear_session(update.effective_chat.id)
    await update.message.reply_text("Session cleared — starting fresh.")


@guard
async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "/start         — show status\n"
        "/status        — cwd + session ID\n"
        "/cd <path>     — change working directory\n"
        "/reset         — clear session (fresh conversation)\n"
        "/run <prompt>  — multiline-friendly prompt\n"
        "/help          — this message\n\n"
        "Any other text goes straight to Claude Code."
    )


@guard
async def cmd_run(update: Update, context: ContextTypes.DEFAULT_TYPE):
    prompt = update.message.text[len("/run"):].strip()
    if not prompt:
        await update.message.reply_text("Usage: /run <your prompt>")
        return
    await _ask_claude(update, context, prompt)


@guard
async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    prompt = update.message.text.strip()
    if prompt:
        await _ask_claude(update, context, prompt)


# ── HTTP endpoint ─────────────────────────────────────────────────────────────

async def handle_ask(request: web.Request) -> web.Response:
    if request.headers.get("Authorization") != f"Bearer {KLAUS_API_TOKEN}":
        return web.Response(status=401, text="Unauthorized")

    try:
        body = await request.json()
        prompt = body.get("prompt", "").strip()
    except Exception:
        return web.Response(status=400, text="Invalid JSON")

    if not prompt:
        return web.Response(status=400, text="Missing prompt")

    session = get_session(WEB_CHAT_ID)
    try:
        output, new_session_id = await run_claude(
            prompt,
            cwd=session["cwd"],
            session_id=session.get("session_id"),
        )
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)

    if new_session_id:
        update_session(WEB_CHAT_ID, session_id=new_session_id)

    _append_conv_log(prompt, output)
    return web.json_response({"response": output})


async def handle_reset(request: web.Request) -> web.Response:
    if request.headers.get("Authorization") != f"Bearer {KLAUS_API_TOKEN}":
        return web.Response(status=401, text="Unauthorized")
    clear_session(WEB_CHAT_ID)
    _clear_conv_log()
    return web.json_response({"ok": True})


async def handle_log(request: web.Request) -> web.Response:
    if request.headers.get("Authorization") != f"Bearer {KLAUS_API_TOKEN}":
        return web.Response(status=401, text="Unauthorized")
    return web.json_response(_read_conv_log())


async def start_web_server():
    app = web.Application()
    app.router.add_post("/ask", handle_ask)
    app.router.add_post("/reset", handle_reset)
    app.router.add_get("/log", handle_log)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "localhost", 8000)
    await site.start()
    log.info("HTTP server listening on port 8000")


# ── main ──────────────────────────────────────────────────────────────────────

async def main_async():
    await start_web_server()

    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("cd", cmd_cd))
    app.add_handler(CommandHandler("reset", cmd_reset))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("run", cmd_run))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))

    log.info("Bot polling…")
    async with app:
        await app.start()
        await app.updater.start_polling()
        await asyncio.Event().wait()  # run forever


if __name__ == "__main__":
    asyncio.run(main_async())
