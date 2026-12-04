from __future__ import annotations

import json
from pathlib import Path

from .context import RepoIndex, safe_read
from .models import Usage
from .prompt import fence
from .providers import Provider
from .static import run_semgrep
from .validate import extract_json

AGENT_INSTRUCTIONS = """

You may use read-only tools before answering. To call a tool, reply with only this JSON:
{"tool": "<name>", "args": {...}}
Tools:
- read_file: {"path": "<repo-relative path>", "start_line": <int>, "end_line": <int>} returns up to 150 lines.
- search_symbol: {"name": "<function or class name>"} returns its definition.
- run_semgrep: {"path": "<repo-relative path>"} returns static-analysis findings for the file.
You have at most {max_steps} tool calls. Use them only when the diff is not enough to decide.
When done, reply with the findings JSON and nothing else."""

MAX_READ_LINES = 150
MAX_TOOL_OUTPUT = 8000


class ToolBox:
    def __init__(self, root: Path, index: RepoIndex | None, semgrep_config: str | None = None):
        self.root = root
        self.index = index
        self.semgrep_config = semgrep_config

    def call(self, name: str, args: dict) -> str:
        try:
            if name == "read_file":
                return self.read_file(str(args.get("path", "")), int(args.get("start_line", 1)),
                                      int(args.get("end_line", MAX_READ_LINES)))
            if name == "search_symbol":
                return self.search_symbol(str(args.get("name", "")))
            if name == "run_semgrep":
                return self.semgrep(str(args.get("path", "")))
        except (TypeError, ValueError) as e:
            return f"error: bad arguments ({e})"
        return f"error: unknown tool {name!r}"

    def read_file(self, path: str, start: int, end: int) -> str:
        src = safe_read(self.root, path)
        if src is None:
            return "error: file not available"
        lines = src.splitlines()
        start = max(1, start)
        end = min(len(lines), max(start, end), start + MAX_READ_LINES - 1)
        return "\n".join(f"{i:>5}  {lines[i - 1]}" for i in range(start, end + 1))

    def search_symbol(self, name: str) -> str:
        if self.index is None:
            return "error: no repository index"
        defs = self.index.lookup(name)[:3]
        if not defs:
            return f"no definition of {name!r} found"
        return "\n\n".join(f"# {d.path} lines {d.start}-{d.end}\n{d.source[:4000]}" for d in defs)

    def semgrep(self, path: str) -> str:
        if safe_read(self.root, path) is None:
            return "error: file not available"
        found = run_semgrep([path], self.root, self.semgrep_config)
        return "\n".join(f"line {f.line_start}: [{f.rule_id}] {f.message}" for f in found) or "no findings"


def _tool_request(text: str) -> dict | None:
    data = extract_json(text)
    return data if isinstance(data, dict) and "tool" in data else None


def run_agent(
    provider: Provider, system: str, user: str, toolbox: ToolBox, max_steps: int, nonce: str
) -> tuple[str, Usage, int]:
    usage = Usage()
    system += AGENT_INSTRUCTIONS.replace("{max_steps}", str(max_steps))
    transcript = user
    for step in range(max_steps + 1):
        c = provider.complete(system, transcript)
        usage.add(c.usage)
        request = _tool_request(c.text)
        if request is None:
            return c.text, usage, step
        if step == max_steps:
            break
        name = str(request["tool"])
        args = request.get("args") if isinstance(request.get("args"), dict) else {}
        result = toolbox.call(name, args)
        transcript += (
            f"\n\nYou called {json.dumps({'tool': name, 'args': args})}. Result:\n"
            + fence("TOOL_RESULT", result[:MAX_TOOL_OUTPUT], nonce)
        )
    transcript += "\n\nTool budget exhausted. Reply with the findings JSON now."
    c = provider.complete(system, transcript)
    usage.add(c.usage)
    return c.text, usage, max_steps
