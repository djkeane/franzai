"""Unit tesztek a src.security modulhoz."""

from __future__ import annotations

import os
import pathlib
from unittest.mock import MagicMock, call, patch

import pytest


# ── safe_path tesztek ──────────────────────────────────────────────────────


def test_safe_path_inside() -> None:
    """Érvényes, FRANZ_DIR-en belüli path visszaadása."""
    from src.security import FRANZ_DIR, safe_path

    result = safe_path("memory/test.jsonl")
    assert result is not None
    assert result.startswith(str(FRANZ_DIR))
    assert "memory" in result


def test_safe_path_outside() -> None:
    """Path traversal esetén None-t ad vissza."""
    from src.security import safe_path

    # Klasszikus path traversal kísérlet
    result = safe_path("../../etc/passwd")
    assert result is None


def test_safe_path_absolute_outside(tmp_path: pathlib.Path) -> None:
    """Abszolút, FRANZ_DIR-en kívüli elérési út szintén None-t ad."""
    from src.security import safe_path

    # /tmp általában nem a FranzAI könyvtáron belül van
    result = safe_path("/tmp/secret")
    # Ha FRANZ_DIR nem /tmp, None-t kell kapni
    from src.security import FRANZ_DIR

    if not str(pathlib.Path("/tmp/secret")).startswith(str(FRANZ_DIR)):
        assert result is None


# ── SAFE_COMMANDS tesztek ──────────────────────────────────────────────────


def test_safe_commands_loaded() -> None:
    """SAFE_COMMANDS nem üres – legalább egy parancs szerepel a whitelist-en."""
    from src.security import SAFE_COMMANDS

    assert isinstance(SAFE_COMMANDS, set)
    assert len(SAFE_COMMANDS) > 0


def test_safe_commands_contains_expected() -> None:
    """Az alapértelmezett whitelist tartalmaz tipikus parancsokat."""
    from src.security import SAFE_COMMANDS

    # A franz.cfg-ben definiált parancsok legalább részben jelen vannak
    expected = {"ls", "cat", "git"}
    assert expected & SAFE_COMMANDS, (
        f"Egy sem szerepel az elvárt parancsok közül: {expected}"
    )


# ── limit_resources tesztek ───────────────────────────────────────────────


def test_limit_resources_calls_setrlimit() -> None:
    """limit_resources meghívja a resource.setrlimit-et CPU és MEM korlátokra."""
    with patch("src.security.resource") as mock_resource:
        mock_resource.RLIMIT_CPU = 0
        mock_resource.RLIMIT_AS = 1

        from src.security import CPU_HARD, CPU_SOFT, MEM_LIMIT, limit_resources

        limit_resources()

        assert mock_resource.setrlimit.call_count == 2
        calls = mock_resource.setrlimit.call_args_list
        # Első hívás: CPU korlátok
        assert calls[0] == call(mock_resource.RLIMIT_CPU, (CPU_SOFT, CPU_HARD))
        # Második hívás: memória korlát
        assert calls[1] == call(mock_resource.RLIMIT_AS, (MEM_LIMIT, MEM_LIMIT))


# ── drop_privileges tesztek ───────────────────────────────────────────────


def test_drop_privileges_nonroot() -> None:
    """Nem root esetén drop_privileges nem hív setuid-ot."""
    with (
        patch("src.security.os.getuid", return_value=1000),
        patch("src.security.os.setuid") as mock_setuid,
        patch("src.security.os.setgid") as mock_setgid,
    ):
        from src.security import drop_privileges

        drop_privileges()

        mock_setuid.assert_not_called()
        mock_setgid.assert_not_called()


def test_drop_privileges_root_switches_to_nobody() -> None:
    """Root esetén drop_privileges setuid/setgid-ot hív a 'nobody' felhasználóhoz."""
    mock_pw = MagicMock()
    mock_pw.pw_uid = 65534
    mock_pw.pw_gid = 65534

    with (
        patch("src.security.os.getuid", return_value=0),
        patch("src.security.os.setuid") as mock_setuid,
        patch("src.security.os.setgid") as mock_setgid,
        patch("src.security.pwd.getpwnam", return_value=mock_pw),
    ):
        from src.security import drop_privileges

        drop_privileges()

        mock_setgid.assert_called_once_with(65534)
        mock_setuid.assert_called_once_with(65534)


# ── log_event tesztek ─────────────────────────────────────────────────────


def test_log_event_creates_file(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """log_event fájlba írja az eseményt."""
    import src.security as _sec

    log_file = tmp_path / "test_session.log"
    mock_log_path = MagicMock(return_value=log_file)

    monkeypatch.setattr(_sec, "_get_session_log", mock_log_path)
    monkeypatch.setattr(_sec, "alert_admin", MagicMock())

    _sec.log_event("TEST", "teszt üzenet")

    assert log_file.is_file()
    content = log_file.read_text(encoding="utf-8")
    assert "TEST" in content
    assert "teszt üzenet" in content
