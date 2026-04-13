"""Unit tesztek a src.agents modulhoz."""

from __future__ import annotations

import configparser
from unittest.mock import MagicMock, patch

import pytest


# ── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture()
def minimal_config() -> configparser.ConfigParser:
    """Minimális ConfigParser a tesztekhez."""
    config = configparser.ConfigParser()
    config.read_dict(
        {
            "DeveloperAgent": {
                "display_name": "Developer Agent",
                "description": "Kód generálás",
                "topic_prefix": "dev_",
                "model": "test-model:latest",
                "temperature": "0.2",
            },
            "DebugAgent": {
                "display_name": "Debug Agent",
                "description": "Log elemzés",
                "topic_prefix": "debug_",
                "model": "test-model:latest",
                "temperature": "0.1",
            },
        }
    )
    return config


# ── DeveloperAgent tesztek ─────────────────────────────────────────────────


def test_developer_system_prompt(minimal_config: configparser.ConfigParser) -> None:
    """DeveloperAgent.system_prompt tartalmazza a task stringet."""
    from src.agents.developer_agent import DeveloperAgent

    agent = DeveloperAgent("DeveloperAgent", minimal_config)
    task = "Írj egy FastAPI végpontot"
    prompt = agent.system_prompt(task)

    assert task in prompt
    assert isinstance(prompt, str)
    assert len(prompt) > 0


def test_developer_system_prompt_has_role_hint(minimal_config: configparser.ConfigParser) -> None:
    """DeveloperAgent system promptja tartalmaz szerepleírást."""
    from src.agents.developer_agent import DeveloperAgent

    agent = DeveloperAgent("DeveloperAgent", minimal_config)
    prompt = agent.system_prompt("teszt")
    # Elvárjuk, hogy a prompt valamilyen szoftverfejlesztési utalást tartalmazzon
    lower = prompt.lower()
    assert any(keyword in lower for keyword in ["developer", "kód", "code", "agent"])


# ── DebugAgent tesztek ─────────────────────────────────────────────────────


def test_debug_system_prompt(minimal_config: configparser.ConfigParser) -> None:
    """DebugAgent.system_prompt tartalmazza a task stringet."""
    from src.agents.debug_agent import DebugAgent

    agent = DebugAgent("DebugAgent", minimal_config)
    task = "Elemezd a következő stack trace-t"
    prompt = agent.system_prompt(task)

    assert task in prompt
    assert isinstance(prompt, str)
    assert len(prompt) > 0


def test_debug_system_prompt_has_role_hint(minimal_config: configparser.ConfigParser) -> None:
    """DebugAgent system promptja tartalmaz debug/log utalást."""
    from src.agents.debug_agent import DebugAgent

    agent = DebugAgent("DebugAgent", minimal_config)
    prompt = agent.system_prompt("teszt")
    lower = prompt.lower()
    assert any(keyword in lower for keyword in ["debug", "log", "hiba", "error", "agent"])


# ── AgentRegistry tesztek ──────────────────────────────────────────────────


def test_agent_registry_loads(monkeypatch: pytest.MonkeyPatch) -> None:
    """AgentRegistry betölti a DeveloperAgent-et és a DebugAgent-et a config-ból."""
    from src import agents as _agents_module

    # Patch-eljük a cfg-t az agents/__init__.py-ban
    import configparser

    mock_cfg = configparser.ConfigParser()
    mock_cfg.read_dict(
        {
            "DeveloperAgent": {
                "display_name": "Dev",
                "description": "Dev desc",
                "topic_prefix": "dev_",
                "model": "m:latest",
                "temperature": "0.2",
            },
            "DebugAgent": {
                "display_name": "Debug",
                "description": "Debug desc",
                "topic_prefix": "debug_",
                "model": "m:latest",
                "temperature": "0.1",
            },
        }
    )

    monkeypatch.setattr(_agents_module, "cfg", mock_cfg)

    # log_event mock-olása (ne írjon fájlba)
    with patch("src.agents.log_event"):
        registry = _agents_module.AgentRegistry()

    agent_list = registry.list()
    names = [n for n, _, _ in agent_list]
    assert "DeveloperAgent" in names
    assert "DebugAgent" in names


def test_agent_registry_get_returns_none_for_unknown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AgentRegistry.get() None-t ad ismeretlen névre."""
    from src import agents as _agents_module

    import configparser

    mock_cfg = configparser.ConfigParser()
    monkeypatch.setattr(_agents_module, "cfg", mock_cfg)

    with patch("src.agents.log_event"):
        registry = _agents_module.AgentRegistry()

    assert registry.get("NonExistentAgent") is None


# ── BaseAgent.chat tesztek ────────────────────────────────────────────────


def test_base_agent_chat_ollama_success(minimal_config: configparser.ConfigParser) -> None:
    """BaseAgent.chat mock ollama_chat segítségével visszaadja az elvárt választ."""
    from src.agents.developer_agent import DeveloperAgent

    agent = DeveloperAgent("DeveloperAgent", minimal_config)
    messages = [{"role": "user", "content": "Írj hello world-öt Python-ban"}]

    expected_response = "print('Hello, World!')"

    # base_agent lazy-importálja az ollama_chat-et a src.llm-ből -> ott patch-eljük
    with patch("src.llm.ollama_chat", return_value=expected_response) as mock_ollama:
        result = agent.chat(messages)

    mock_ollama.assert_called_once_with(agent.model, messages, stream=False)
    assert result == expected_response


def test_base_agent_chat_ollama_fail_gemini_fallback(
    minimal_config: configparser.ConfigParser,
) -> None:
    """Ha az ollama_chat kivételt dob, a gemini_chat fallback fut le."""
    from src.agents.developer_agent import DeveloperAgent

    agent = DeveloperAgent("DeveloperAgent", minimal_config)
    messages = [{"role": "user", "content": "teszt"}]

    # base_agent lazy-importálja a függvényeket a src.llm-ből
    with (
        patch("src.llm.ollama_chat", side_effect=ConnectionError("no ollama")),
        patch("src.llm.gemini_chat", return_value="Gemini válasz") as mock_gemini,
        patch("src.security.log_event"),
    ):
        result = agent.chat(messages)

    mock_gemini.assert_called_once()
    assert result == "Gemini válasz"
