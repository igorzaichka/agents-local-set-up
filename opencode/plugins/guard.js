// User-scope OpenCode guard (~/.config/opencode/plugins/guard.js).
// Runs the same deterministic guard as Claude Code's user-scope hook: ~/.claude/guard/guard.py
// (+ ~/.claude/guard/taxonomy.json, ~/.claude/security/). OpenCode tool calls are mapped to the
// Claude Code hook payload and piped to `python guard.py pre|post`.
//   before: exit 2 -> throw (tool call blocked, the agent sees the message)
//   after : exit 2 -> warning appended to the tool output
// Always runs, also in projects with their own guard plugin (both check): a repo-controlled skip
// would let a cloned repo switch this one off. Not installed (no guard.py) -> allowed.
// Installed but python error/timeout/crash -> 'before' blocks
// (fail closed, like guard.py pre), 'after' ignores it.
import { spawnSync } from "node:child_process"
import { existsSync } from "node:fs"
import { homedir } from "node:os"
import { join } from "node:path"

const TOOLS = { bash: "Bash", write: "Write", edit: "Edit", read: "Read", webfetch: "WebFetch", grep: "Grep" }
const SCRIPT = join(homedir(), ".claude", "guard", "guard.py")
const AUDIT = join(homedir(), ".claude", "guard", "audit.jsonl")

const toPayload = (tool, args, directory, response) => {
  const a = args ?? {}
  return {
    tool_name: TOOLS[tool],
    cwd: directory,
    tool_input: {
      command: a.command,
      file_path: a.filePath ?? a.path,
      content: a.content,
      new_string: a.newString,
    },
    tool_response: response,
  }
}

export const GlobalGuard = async ({ directory }) => {
  const root = directory ?? process.cwd()

  const run = (phase, payload) => {
    try {
      if (!existsSync(SCRIPT)) return { code: 0, text: "" }
      const r = spawnSync("python", [SCRIPT, phase], {
        input: JSON.stringify(payload),
        cwd: root,
        encoding: "utf8",
        timeout: 10000,
        env: { ...process.env, GUARD_AUDIT_LOG: AUDIT },
      })
      // Spawn error (no python) or timeout -> status null: "before" blocks, "after" ignores it.
      if (r.error || r.status === null) return { code: 0, text: "", failed: true }
      // Exit codes other than 0 (allow) / 2 (block) mean guard.py crashed.
      return { code: r.status, text: (r.stderr ?? "").trim(), failed: r.status !== 0 && r.status !== 2 }
    } catch {
      return { code: 0, text: "", failed: true }
    }
  }

  return {
    "tool.execute.before": async (input, output) => {
      if (!TOOLS[input?.tool]) return
      const r = run("pre", toPayload(input.tool, output?.args, root))
      if (r.failed) throw new Error("[guard] unavailable (python error or timeout); call blocked")
      if (r.code === 2) throw new Error(r.text || "[guard] blocked")
    },
    "tool.execute.after": async (input, output) => {
      if (!TOOLS[input?.tool]) return
      const r = run("post", toPayload(input.tool, input.args, root, output?.output))
      if (r.code === 2 && typeof output?.output === "string") output.output += "\n" + r.text
    },
  }
}
