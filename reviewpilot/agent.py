"""Bounded tool loop (condition C5): the "agent" in ReviewPilot.

The model may request read-only tools before giving its findings. The protocol is plain
JSON in text, so it works with every provider (including local models without native
tool calling). Safety properties:
  * tools are read-only and confined to the repository root;
  * at most `max_steps` tool calls, then the model must answer;
  * tool output is fenced as untrusted data, like the diff itself.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .context import RepoIndex, safe_read
from .models import Usage
from .prompt import _fence
from .providers import Provider
from .static import run_semgrep
from .validate import extract_json

AGENT_ADDENDUM = """

You may use read-only tools before answering. To call a tool, reply with ONLY this JSON:
{"tool": "<name>", "args": {...}}
Available tools:
- read_file: {"path": "<repo-relative path>", "start_line": <int>, "end_line": <int>} - returns up to 150 lines.
- search_symbol: {"name": "<function or class name>"} - returns where it is defined and its source.
- run_semgrep: {"path": "<repo-relative path>"} - returns static-analysis findings for that file.
You have at most {max_steps} tool calls. Use them only when the diff alone is not enough to decide.
When you are done, reply with the findings JSON described above (and nothing else)."""


@dataclass
class AgentTrace:
    steps: list[dict] = field(default_factory=list)


class ToolBox:
    def __init__(self, root: Path, index: RepoIndex | None, semgrep_config: str | None = None):
        self.root = root
        self.index = index
        self.semgrep_config = semgrep_config

    def call(self, name: str, args: dict) -> str:
        try:
            if name == "read_file":
                return self.read_file(str(args.get("path", "")), int(args.get("start_line", 1)),
                                      int(args.get("end_line", 150)))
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
        end = min(len(lines), max(start, end), start + 149)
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
        fs = run_semgrep([path], self.root, self.semgrep_config)
        if not fs:
            return "no findings"
        return "\n".join(f"line {f.line_start}: [{f.rule_id}] {f.message}" for f in fs)


def run_agent(
    provider: Provider,
    system: str,
    user: str,
    toolbox: ToolBox,
    max_steps: int,
    nonce: str,
) -> tuple[str, Usage, AgentTrace]:
    """Run the loop and return the final raw model text (expected: findings JSON)."""
    usage = Usage()
    trace = AgentTrace()
    system = system + AGENT_ADDENDUM.replace("{max_steps}", str(max_steps))
    transcript = user
    for step in range(max_steps + 1):
        c = provider.complete(system, transcript)
        usage.add(c.usage)
        data = extract_json(c.text)
        if isinstance(data, dict) and "tool" in data and step < max_steps:
            name = str(data.get("tool"))
            args = data.get("args") if isinstance(data.get("args"), dict) else {}
            result = toolbox.call(name, args)
            trace.steps.append({"tool": name, "args": args, "result_chars": len(result)})
            transcript += (
                f"\n\nYou called {json.dumps({'tool': name, 'args': args})}. Result:\n"
                + _fence("TOOL_RESULT", result[:8000], nonce)
            )
            continue
        if isinstance(data, dict) and "tool" in data:
            transcript += "\n\nTool budget exhausted. Reply with the findings JSON now."
            c = provider.complete(system, transcript)
            usage.add(c.usage)
        return c.text, usage, trace
    return '{"findings": []}', usage, trace
