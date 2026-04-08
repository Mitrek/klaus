#!/usr/bin/env node
// Thin wrapper around the Claude Code SDK for use by bot.py
const { query } = require("@anthropic-ai/claude-code");

async function main() {
  const { prompt, cwd, session_id } = JSON.parse(process.argv[2]);

  const options = { maxTurns: 1 };
  if (session_id) options.resume = session_id;

  let text = "";
  let new_session_id = session_id || null;

  for await (const msg of query({ prompt, cwd, options })) {
    if (msg.type === "assistant") {
      for (const block of (msg.message?.content || [])) {
        if (block.type === "text") text += block.text;
      }
    } else if (msg.type === "system" && msg.session_id) {
      new_session_id = msg.session_id;
    } else if (msg.type === "result") {
      if (msg.session_id) new_session_id = msg.session_id;
      if (!text) text = msg.result || "";
    }
  }

  process.stdout.write(JSON.stringify({ text: text.trim(), session_id: new_session_id }));
}

main().catch(e => {
  process.stdout.write(JSON.stringify({ text: "", error: e.message }));
  process.exit(1);
});
