"""Unit tesztek a src.llm modulhoz."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest


# ── ollama_chat tesztek ────────────────────────────────────────────────────


def test_ollama_chat_success() -> None:
    """ollama_chat sikeres esetben a message.content-et adja vissza."""
    mock_response = MagicMock()
    mock_response.raise_for_status = MagicMock()
    mock_response.json.return_value = {"message": {"content": "ok"}}

    with patch("src.llm._req") as mock_req:
        mock_req.post.return_value = mock_response

        from src.llm import OLLAMA_URLS, ollama_chat

        result = ollama_chat("test-model:latest", [{"role": "user", "content": "hi"}], stream=False)

    assert result == "ok"


def test_ollama_chat_all_fail_raises() -> None:
    """Ha minden URL 500-at (hibát) ad, ConnectionError-t dob."""
    import requests

    mock_response = MagicMock()
    mock_response.raise_for_status.side_effect = requests.HTTPError("500 Server Error")

    with (
        patch("src.llm._req") as mock_req,
        patch("src.llm.log_event"),
    ):
        mock_req.post.return_value = mock_response

        from src.llm import ollama_chat

        with pytest.raises(ConnectionError):
            ollama_chat("test-model:latest", [{"role": "user", "content": "hi"}], stream=False)


def test_ollama_chat_stream_returns_response() -> None:
    """Streaming módban requests.Response objektumot ad vissza."""
    mock_response = MagicMock()
    mock_response.raise_for_status = MagicMock()

    with patch("src.llm._req") as mock_req:
        mock_req.post.return_value = mock_response

        from src.llm import ollama_chat

        result = ollama_chat("test-model:latest", [{"role": "user", "content": "hi"}], stream=True)

    assert result is mock_response


# ── get_answer fallback tesztek ────────────────────────────────────────────


def test_get_answer_fallback_to_gemini() -> None:
    """Ha az ollama_chat sikertelen, gemini_chat-hez esik vissza."""
    with (
        patch("src.llm.ollama_chat", side_effect=ConnectionError("no ollama")),
        patch("src.llm.gemini_chat", return_value="Gemini válasz") as mock_gemini,
        patch("src.llm.log_event"),
    ):
        from src.llm import get_answer

        result = get_answer([{"role": "user", "content": "kérdés"}])

    mock_gemini.assert_called_once()
    assert result == "Gemini válasz"


def test_get_answer_fallback_to_claude() -> None:
    """Ha ollama + gemini is sikertelen, claude_chat placeholder-t hív."""
    with (
        patch("src.llm.ollama_chat", side_effect=ConnectionError("no ollama")),
        patch("src.llm.gemini_chat", return_value="[GEMINI_ERROR] timeout"),
        patch("src.llm.claude_chat", return_value="[CLAUDE-FALLBACK] stub") as mock_claude,
        patch("src.llm.log_event"),
    ):
        from src.llm import get_answer

        result = get_answer([{"role": "user", "content": "kérdés"}])

    mock_claude.assert_called_once()
    assert "[CLAUDE-FALLBACK]" in result


def test_get_answer_primary_success() -> None:
    """Ha az ollama_chat elsőre sikeres, közvetlenül visszaadja az eredményt."""
    with (
        patch("src.llm.ollama_chat", return_value="elsődleges válasz"),
        patch("src.llm.gemini_chat") as mock_gemini,
        patch("src.llm.log_event"),
    ):
        from src.llm import get_answer

        result = get_answer([{"role": "user", "content": "hi"}])

    mock_gemini.assert_not_called()
    assert result == "elsődleges válasz"


# ── parse_tool_calls tesztek ──────────────────────────────────────────────


def test_parse_tool_calls() -> None:
    """parse_tool_calls helyesen parse-olja a ```tool blokkot."""
    from src.llm import parse_tool_calls

    text = (
        "Valami szöveg\n"
        "```tool\n"
        '{"tool": "bash", "args": {"command": "ls -la"}}\n'
        "```\n"
        "Még valami szöveg"
    )
    calls = parse_tool_calls(text)

    assert len(calls) == 1
    assert calls[0]["tool"] == "bash"
    assert calls[0]["args"]["command"] == "ls -la"


def test_parse_tool_calls_multiple() -> None:
    """parse_tool_calls több blokkot is feldolgoz."""
    from src.llm import parse_tool_calls

    text = (
        "```tool\n"
        '{"tool": "bash", "args": {"command": "pwd"}}\n'
        "```\n"
        "közbülső szöveg\n"
        "```tool\n"
        '{"tool": "read_file", "args": {"path": "/tmp/x.txt"}}\n'
        "```"
    )
    calls = parse_tool_calls(text)

    assert len(calls) == 2
    assert calls[0]["tool"] == "bash"
    assert calls[1]["tool"] == "read_file"


def test_parse_tool_calls_invalid_json_skipped() -> None:
    """Hibás JSON-t tartalmazó tool blokk átugrásra kerül."""
    from src.llm import parse_tool_calls

    text = "```tool\nNOT_JSON{{{\n```"
    calls = parse_tool_calls(text)
    assert calls == []


def test_parse_tool_calls_empty_text() -> None:
    """Üres szövegre üres listát ad vissza."""
    from src.llm import parse_tool_calls

    assert parse_tool_calls("") == []


# ── strip_tool_blocks tesztek ─────────────────────────────────────────────


def test_strip_tool_blocks() -> None:
    """strip_tool_blocks eltávolítja a tool blokkokat a szövegből."""
    from src.llm import strip_tool_blocks

    text = (
        "Előzetes szöveg\n"
        "```tool\n"
        '{"tool": "bash", "args": {}}\n'
        "```\n"
        "Utólagos szöveg"
    )
    result = strip_tool_blocks(text)

    assert "```tool" not in result
    assert "Előzetes szöveg" in result
    assert "Utólagos szöveg" in result


def test_strip_tool_blocks_no_blocks() -> None:
    """Tool blokk nélküli szöveget változatlanul hagyja."""
    from src.llm import strip_tool_blocks

    text = "Sima szöveg, nincs tool blokk"
    result = strip_tool_blocks(text)
    assert result == text


def test_strip_tool_blocks_only_block() -> None:
    """Csak tool blokkból álló szöveg esetén üres stringet (vagy whitespace-t) ad."""
    from src.llm import strip_tool_blocks

    text = "```tool\n{}\n```"
    result = strip_tool_blocks(text)
    assert result.strip() == ""


# ── StreamParser tesztek ──────────────────────────────────────────────────


def test_stream_parser_plain_text() -> None:
    """StreamParser plain szöveget változatlanul adja át."""
    from src.llm import StreamParser

    parser = StreamParser()
    out = parser.feed("Helló Franz!")
    out += parser.flush()
    assert "Helló Franz!" in out or "Helló Franz!" in parser.full_text


def test_stream_parser_extracts_tool_call() -> None:
    """StreamParser felismeri és kiszedi a tool-blokkat."""
    from src.llm import StreamParser

    parser = StreamParser()
    payload = '```tool\n{"tool": "bash", "args": {"command": "ls"}}\n```'
    parser.feed(payload)
    parser.flush()

    assert len(parser.tool_calls) == 1
    assert parser.tool_calls[0]["tool"] == "bash"
