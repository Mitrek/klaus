import asyncio
import json
import logging
import os
import re
from typing import Optional, Tuple

log = logging.getLogger(__name__)
ANSI_ESCAPE = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")


async def run_claude(
    prompt: str,
    cwd: str,
    session_id: Optional[str] = None,
) -> Tuple[str, Optional[str]]:
    cmd = [
        "sudo", "-u", "claudebot", "--preserve-env=HOME",
        "/root/.local/bin/claude", "--print", "--verbose", "--output-format", "stream-json",
        "--dangerously-skip-permissions",
    ]
    if session_id:
        cmd += ["--resume", session_id]
    cmd.append(prompt)

    # Strip ANTHROPIC_API_KEY so Claude Code falls back to OAuth credentials
    # Set HOME explicitly so claudebot's claude finds /home/claudebot/.claude/ not /root/.claude/
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    env["HOME"] = "/home/klaus"

    log.info("Running: %s (cwd=%s)", " ".join(cmd), cwd)
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=cwd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )
        stdout, stderr = await proc.communicate()
    except FileNotFoundError:
        return "Error: `claude` CLI not found. Is Claude Code installed and on PATH?", None
    except Exception as e:
        return f"Error spawning claude: {e}", None

    log.info("Exit code: %d | stdout: %d bytes | stderr: %d bytes",
             proc.returncode, len(stdout), len(stderr))
    if stderr:
        log.warning("stderr: %s", stderr.decode(errors="replace")[:500])

    output_text = ""
    new_session_id = session_id

    for line in stdout.decode(errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue

        msg_type = obj.get("type")

        if msg_type == "assistant":
            content = obj.get("message", {}).get("content", [])
            for block in content:
                if isinstance(block, dict) and block.get("type") == "text":
                    output_text += block["text"]

        elif msg_type == "result":
            new_session_id = obj.get("session_id") or session_id
            if not output_text:
                output_text = obj.get("result", "")

    if not output_text:
        err = stderr.decode(errors="replace").strip()
        output_text = f"No output.\n{err}" if err else "No output."

    output_text = ANSI_ESCAPE.sub("", output_text).strip()
    return output_text, new_session_id


def kill_session(cwd: str):
    pass
