import html
import re
from io import BytesIO

from telegram import Update
from telegram.constants import ParseMode

ANSI_ESCAPE = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")
MAX_LEN = 3800


def clean(text: str) -> str:
    return ANSI_ESCAPE.sub("", text).strip()


def markdown_to_html(text: str) -> str:
    """Convert Claude's markdown output to Telegram-supported HTML."""

    # 1. Extract fenced code blocks to protect them from other transforms
    code_blocks: list[str] = []

    def stash_code_block(m: re.Match) -> str:
        lang = m.group(1).strip()
        code = html.escape(m.group(2))
        tag = f'<pre><code class="language-{lang}">{code}</code></pre>' if lang else f"<pre>{code}</pre>"
        code_blocks.append(tag)
        return f"\x00CODE{len(code_blocks) - 1}\x00"

    text = re.sub(r"```(\w*)\n?(.*?)```", stash_code_block, text, flags=re.DOTALL)

    # 2. Extract inline code
    inline_codes: list[str] = []

    def stash_inline_code(m: re.Match) -> str:
        inline_codes.append(f"<code>{html.escape(m.group(1))}</code>")
        return f"\x00INLINE{len(inline_codes) - 1}\x00"

    text = re.sub(r"`([^`\n]+)`", stash_inline_code, text)

    # 3. Escape HTML entities in the remaining text
    text = html.escape(text)

    # 4. Headings → bold
    text = re.sub(r"^#{1,6}\s+(.+)$", r"<b>\1</b>", text, flags=re.MULTILINE)

    # 5. Bold **text** or __text__
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"__(.+?)__", r"<b>\1</b>", text)

    # 6. Italic *text* or _text_ (single, not double)
    text = re.sub(r"\*(?!\*)(.+?)(?<!\*)\*", r"<i>\1</i>", text)
    text = re.sub(r"_(?!_)(.+?)(?<!_)_", r"<i>\1</i>", text)

    # 7. Strikethrough ~~text~~
    text = re.sub(r"~~(.+?)~~", r"<s>\1</s>", text)

    # 8. Horizontal rules
    text = re.sub(r"^[-*_]{3,}\s*$", "─────────────────────", text, flags=re.MULTILINE)

    # 9. Restore inline code and code blocks
    for i, tag in enumerate(inline_codes):
        text = text.replace(f"\x00INLINE{i}\x00", tag)
    for i, tag in enumerate(code_blocks):
        text = text.replace(f"\x00CODE{i}\x00", tag)

    return text.strip()


async def send_response(update: Update, text: str):
    text = clean(text)

    if not text:
        await update.message.reply_text("(empty response)")
        return

    formatted = markdown_to_html(text)

    if len(formatted) <= MAX_LEN:
        await update.message.reply_text(formatted, parse_mode=ParseMode.HTML)
        return

    # Too long — send as file (plain text, no markup needed)
    bio = BytesIO(text.encode())
    bio.name = "output.txt"
    await update.message.reply_document(
        bio,
        filename="output.txt",
        caption=f"Output too long ({len(text):,} chars), sending as file.",
    )
