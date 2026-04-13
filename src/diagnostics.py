"""Diagnostics command: system health overview for FranzAI."""

from __future__ import annotations

import os
import pathlib
import urllib.request

try:
    import requests as _req

    _HAS_REQUESTS = True
except ImportError:
    _HAS_REQUESTS = False

try:
    from rich.console import Console
    from rich.table import Table

    _console = Console(highlight=False)
    _RICH = True
except ImportError:
    _RICH = False
    _console = None  # type: ignore[assignment]

from src.config import cfg
from src.llm import OLLAMA_URLS
from src.security import FRANZ_DIR, LOG_DIR, log_event


def run_diagnostics() -> None:
    """Print a comprehensive health report to stdout."""
    memory_dir = FRANZ_DIR / "memory"

    _h("=== FranzAI v4.0 Diagnostics ===")

    # ── Directory permissions ──────────────────────────────────
    _h("\n📂 Directory permissions")
    for d in [FRANZ_DIR, memory_dir, LOG_DIR]:
        if d.exists():
            mode = oct(d.stat().st_mode)[-3:]
            _p(f"  {d}: {mode}")
        else:
            _p(f"  {d}: [missing]")

    # ── Configuration ──────────────────────────────────────────
    _h("\n⚙️  Configuration (franz.cfg)")
    for sec in cfg.sections():
        _p(f"  [{sec}]")
        for k, v in cfg[sec].items():
            _p(f"    {k} = {v}")

    # ── Memory & log sizes ─────────────────────────────────────
    _h("\n💾 Storage")
    mem_sz = sum(f.stat().st_size for f in memory_dir.glob("*.jsonl")) if memory_dir.exists() else 0
    log_sz = sum(f.stat().st_size for f in LOG_DIR.glob("*.log")) if LOG_DIR.exists() else 0
    _p(f"  Memory files : {mem_sz / 1024:.1f} KB")
    _p(f"  Log files    : {log_sz / 1024:.1f} KB")

    # ── Ollama endpoints ───────────────────────────────────────
    _h("\n🤖 Ollama endpoints")
    for url in OLLAMA_URLS:
        tags_url = url.replace("/api/chat", "/api/tags")
        try:
            if _HAS_REQUESTS:
                r = _req.get(tags_url, timeout=4)
                models = [m["name"] for m in r.json().get("models", [])]
                _p(f"  ✅ {url}")
                _p(f"     Models: {', '.join(models[:6]) or '(none)'}")
            else:
                urllib.request.urlopen(tags_url, timeout=4)
                _p(f"  ✅ {url}")
        except Exception as exc:
            _p(f"  ❌ {url}: {exc}")

    # ── API keys ───────────────────────────────────────────────
    _h("\n🔑 API keys")
    _p(f"  Gemini      : {'present' if os.getenv('GEMINI_API_KEY') else 'missing'}")
    _p(f"  Anthropic   : {'present' if os.getenv('ANTHROPIC_API_KEY') else 'missing'}")

    # ── Agents ────────────────────────────────────────────────
    try:
        from src.agents import AgentRegistry

        registry = AgentRegistry(cfg)
        agents = registry.list()
        _h(f"\n🧠 Loaded agents ({len(agents)})")
        for name, display, desc in agents:
            _p(f"  • {display}: {desc}")
    except Exception as exc:
        _p(f"  ⚠️  Could not load agents: {exc}")

    # ── Plugins ────────────────────────────────────────────────
    try:
        from src.hooks import list_hooks

        hooks = list_hooks()
        _h(f"\n🔌 Loaded plugins ({len(hooks)})")
        for h in hooks:
            _p(f"  • {h}")
    except Exception as exc:
        _p(f"  ⚠️  Could not load plugins: {exc}")

    _h("")


def _h(text: str) -> None:
    """Print a section header."""
    if _RICH:
        _console.print(f"[bold cyan]{text}[/bold cyan]")
    else:
        print(text)


def _p(text: str) -> None:
    """Print a regular line."""
    if _RICH:
        _console.print(text)
    else:
        print(text)
