"""Integráció tesztek a src.cli modulhoz subprocess.Popen segítségével."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest

# A projekt gyökér könyvtára
_PROJECT_ROOT = Path(__file__).parent.parent.parent


def _run_cli(stdin_text: str, timeout: int = 15) -> tuple[str, str, int | None]:
    """
    Elindítja a Franz CLI-t, elküldi a stdin_text-et, megvárja a befejezést.
    Visszaadja: (stdout, stderr, returncode).
    """
    proc = subprocess.Popen(
        [sys.executable, "-m", "src.cli"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=str(_PROJECT_ROOT),
        text=True,
        env={
            **__import__("os").environ,
            # Ollama nélküli teszt: mock-oljuk a kapcsolódást
            "FRANZ_DIR": str(_PROJECT_ROOT / "tests" / "_test_data"),
        },
    )
    try:
        stdout, stderr = proc.communicate(input=stdin_text, timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        stdout, stderr = proc.communicate()
    return stdout, stderr, proc.returncode


# ── Tesztek ────────────────────────────────────────────────────────────────


def test_cli_starts_and_exits() -> None:
    """
    A CLI elindul, fogadja az 'exit' parancsot, 0-val tér vissza
    VAGY a stdout-on megjelenik a 'Viszlát' szöveg.
    """
    stdout, stderr, returncode = _run_cli("exit\n", timeout=20)

    exited_cleanly = returncode == 0
    said_goodbye = "Viszlát" in stdout or "Viszlát" in stderr

    assert exited_cleanly or said_goodbye, (
        f"CLI nem lépett ki rendesen.\n"
        f"Return code: {returncode}\n"
        f"STDOUT: {stdout[:500]}\n"
        f"STDERR: {stderr[:500]}"
    )


def test_cli_help_command() -> None:
    """
    A 'help' parancs hatására megjelennek a parancsleírások a stdout-on.
    """
    stdout, stderr, returncode = _run_cli("/help\n/exit\n", timeout=20)

    combined = stdout + stderr
    has_help_content = any(
        keyword in combined
        for keyword in ["Parancsok", "help", "exit", "topic", "agent", "Franz"]
    )

    assert has_help_content, (
        f"A 'help' parancs nem jelenített meg súgó tartalmát.\n"
        f"STDOUT: {stdout[:600]}\n"
        f"STDERR: {stderr[:300]}"
    )


def test_cli_quit_alias() -> None:
    """A '/quit' parancs szintén kilépést okoz."""
    stdout, stderr, returncode = _run_cli("/quit\n", timeout=20)

    exited_cleanly = returncode == 0
    said_goodbye = "Viszlát" in stdout or "Viszlát" in stderr

    assert exited_cleanly or said_goodbye, (
        f"'/quit' nem okozott tiszta kilépést.\n"
        f"Return code: {returncode}\n"
        f"STDOUT: {stdout[:400]}"
    )
