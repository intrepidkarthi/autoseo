"""LLM access, tiered by cost. Claude only.

Every article, retitle, FAQ, quick answer and translation goes through the Claude Code CLI on the
subscription token (CLAUDE_CODE_OAUTH_TOKEN, from `claude setup-token`): a flat fee rather than a
metered key. Gemini was removed on 2026-11-29. Its prepaid credit ran out on 2026-11-06, and
nothing was written for three weeks while every run finished green.

Locally, the CLI's own login works the same way; no token is needed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from enum import StrEnum

from autoseo.core.config import ConfigError
from autoseo.core.log import get_logger

log = get_logger(__name__)


class Tier(StrEnum):
    FREE = "free"        # the workhorse; the name predates the move off Gemini's free tier
    CHEAP = "cheap"
    PREMIUM = "premium"  # opt-in, for long-form where quality justifies the larger model


# Aliases, not pinned ids: a pinned id rots silently and takes the pipeline with it.
CLAUDE_MODELS = {Tier.FREE: "sonnet", Tier.CHEAP: "sonnet", Tier.PREMIUM: "opus"}

# Replaces Claude Code's own system prompt, which is about editing a codebase. Every prompt in
# compose/ and act/ already carries its full instructions; this only keeps the reply to the
# document itself, which is what the parsers downstream expect.
CLAUDE_SYSTEM = ("You are a writer. Follow the user's instructions exactly and reply with only the "
                 "requested text: no preamble, no closing remarks, no code fences around the whole "
                 "reply unless the instructions ask for them.")

# A long article plus Claude Code's startup. A run that waits costs nothing; one that gives up
# loses the piece.
CLAUDE_TIMEOUT = 600

# Failures that mean every later call fails the same way: usage cap, revoked token, no login.
CLAUDE_FATAL = ("usage limit", "rate limit", "limit reached", "401", "403", "authentication",
                "oauth", "invalid api key", "not logged in", "credit balance")

_CLAUDE_DEAD = ""


def flag_dead_model() -> None:
    """Mark this CI step so the workflow turns the run red at its end.

    The ::error annotations alone did not: from 2026-11-06 the planner caught every refusal per
    item, the run finished green, and three weeks passed with no article and no red run.
    """
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as fh:
            fh.write("llm_dead=1\n")


def complete(prompt: str, tier: Tier = Tier.FREE, temperature: float = 0.85,
             max_tokens: int = 16384) -> str:
    """One completion. `temperature` and `max_tokens` are accepted for the call sites' sake; the
    Claude CLI exposes neither, and its defaults suit long-form prose."""
    return _claude(prompt, tier)


def _claude(prompt: str, tier: Tier) -> str:
    """One completion through `claude -p`, as a plain writer.

    Run from an empty directory with no tools, MCP servers or slash commands, so it cannot read
    this repo, pick up a CLAUDE.md, or do anything but answer. The prompt goes over stdin: a long
    article prompt as an argument can pass ARG_MAX.
    """
    global _CLAUDE_DEAD
    if _CLAUDE_DEAD:
        # Same discipline as the 402: one alarm, then fail fast rather than make thirty calls that
        # each wait for the same refusal.
        raise RuntimeError(f"Claude unavailable: {_CLAUDE_DEAD}")
    exe = shutil.which("claude")
    if not exe:
        raise ConfigError("the Claude Code CLI is not installed: npm install -g @anthropic-ai/claude-code")

    cmd = [exe, "-p", "--model", CLAUDE_MODELS[tier], "--output-format", "json",
           "--tools", "", "--strict-mcp-config", "--disable-slash-commands",
           "--no-session-persistence", "--system-prompt", CLAUDE_SYSTEM]
    with tempfile.TemporaryDirectory() as cwd:
        try:
            proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=cwd,
                                  timeout=CLAUDE_TIMEOUT)
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"Claude timed out after {CLAUDE_TIMEOUT}s") from None

    try:
        reply = json.loads(proc.stdout)
    except ValueError:
        reply = {"is_error": True, "result": (proc.stderr or proc.stdout).strip()}
    text = (reply.get("result") or "").strip()
    if proc.returncode or reply.get("is_error") or not text:
        detail = (text or proc.stderr.strip() or f"exit {proc.returncode}")[:300]
        if any(k in detail.lower() for k in CLAUDE_FATAL):
            _CLAUDE_DEAD = detail
            print("::error title=Claude unavailable::Claude refused to compose — no article, "
                  "retitle, FAQ or translation can be written until this clears. A usage cap "
                  "resets on its own; an auth error means CLAUDE_CODE_OAUTH_TOKEN needs "
                  "replacing (`claude setup-token`). Detail: " + detail[:160])
            flag_dead_model()
        raise RuntimeError(f"Claude: {detail}")
    return text
