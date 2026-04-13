"""Unit tesztek a src.memory modulhoz."""

from __future__ import annotations

import json
import pathlib
from typing import List

import pytest


# ── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture()
def memory_dir(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> pathlib.Path:
    """Felülírja a memory modul MEMORY_DIR-ét tmp_path-ra."""
    mem_dir = tmp_path / "memory"
    mem_dir.mkdir()

    import src.memory as _mem

    monkeypatch.setattr(_mem, "MEMORY_DIR", mem_dir)
    monkeypatch.setattr(_mem, "ACTIVE_TOPIC_FILE", mem_dir / ".active_topic")
    return mem_dir


# ── Tesztek ────────────────────────────────────────────────────────────────


def test_save_and_load(memory_dir: pathlib.Path) -> None:
    """Mentés után visszaolvasva ugyanaz a content kerül vissza."""
    import src.memory as _mem

    _mem.save_memory("test_topic", "user", "Helló Franz!")
    _mem.save_memory("test_topic", "assistant", "Szia!")

    history = _mem.load_topic_history("test_topic")
    assert len(history) == 2
    assert history[0]["role"] == "user"
    assert history[0]["content"] == "Helló Franz!"
    assert history[1]["role"] == "assistant"
    assert history[1]["content"] == "Szia!"


def test_snapshot_revert(memory_dir: pathlib.Path) -> None:
    """Snapshot létrehozás és visszaállítás – az eredeti tartalom visszajön."""
    import src.memory as _mem

    topic = "snap_topic"
    _mem.save_memory(topic, "user", "eredeti üzenet")

    bak_path = _mem.make_snapshot(topic)
    assert bak_path, "make_snapshot üres stringet adott vissza"
    assert pathlib.Path(bak_path).is_file(), "Backup fájl nem jött létre"

    # Felülírjuk az eredetit
    _mem.save_memory(topic, "user", "módosított üzenet")

    # Visszaállítás
    bak_name = pathlib.Path(bak_path).name
    ok = _mem.revert_snapshot(topic, bak_name)
    assert ok, "revert_snapshot False-t adott vissza"

    history = _mem.load_topic_history(topic)
    assert len(history) == 1
    assert history[0]["content"] == "eredeti üzenet"


def test_search(memory_dir: pathlib.Path) -> None:
    """Keresés kulcsszóra + role-szűrő."""
    import src.memory as _mem

    topic = "search_topic"
    _mem.save_memory(topic, "user", "Python kód debuggolás")
    _mem.save_memory(topic, "assistant", "Próbáld a pdb modult")
    _mem.save_memory(topic, "user", "Docker hiba")

    # Kulcsszóra keresés (role nélkül)
    results = _mem.search_memory(topic, "Python")
    assert len(results) == 1
    assert results[0]["content"] == "Python kód debuggolás"

    # Role-szűrővel
    results_user = _mem.search_memory(topic, "Python", role="user")
    assert len(results_user) == 1

    results_asst = _mem.search_memory(topic, "Python", role="assistant")
    assert len(results_asst) == 0


def test_malformed_lines(memory_dir: pathlib.Path) -> None:
    """Hibás JSON sorok átugrása – a valid sorok betöltődnek."""
    import src.memory as _mem

    topic = "malformed_topic"
    topic_file = memory_dir / f"{topic}.jsonl"

    valid_entry = json.dumps(
        {"timestamp": "2026-01-01T10:00:00", "role": "user", "content": "valid"}
    )
    topic_file.write_text(
        f"{valid_entry}\n"
        "NOT_VALID_JSON{{{\n"
        '{"timestamp": "2026-01-01T11:00:00", "role": "assistant", "content": "also valid"}\n',
        encoding="utf-8",
    )

    history = _mem.load_topic_history(topic)
    assert len(history) == 2
    assert history[0]["content"] == "valid"
    assert history[1]["content"] == "also valid"


def test_list_topics(memory_dir: pathlib.Path) -> None:
    """list_topics visszaadja a JSONL fájlok neveit."""
    import src.memory as _mem

    _mem.save_memory("alpha", "user", "x")
    _mem.save_memory("beta", "user", "y")

    topics = _mem.list_topics()
    assert "alpha" in topics
    assert "beta" in topics


def test_truncate_history() -> None:
    """truncate_history megőrzi a system üzenetet és a legutóbbi keep elemet."""
    from src.memory import truncate_history

    messages = [{"role": "system", "content": "sys"}]
    for i in range(30):
        messages.append({"role": "user" if i % 2 == 0 else "assistant", "content": str(i)})

    truncated = truncate_history(messages, keep=10)
    system_msgs = [m for m in truncated if m["role"] == "system"]
    non_system = [m for m in truncated if m["role"] != "system"]
    assert len(system_msgs) == 1
    assert len(non_system) == 10
