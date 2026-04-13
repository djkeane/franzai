# FranzAI

**Intelligens agentic terminál-asszisztens – DömösAiTech 2026**

Franz egy nyílt forráskódú, terminálban futó AI asszisztens, amely:
- helyi Ollama LLM-ekkel dolgozik (Gemini/Claude fallback-kel),
- beépített tool-rendszerrel hajt végre shell-, fájl- és hálózati parancsokat,
- bővíthető agenseket és plugin hook-okat támogat,
- JSONL-alapú téma-memóriát és snapshot/revert rendszert nyújt.

---

## Tartalom

1. [Mi Franz?](#mi-franz)
2. [Telepítés](#telepítés)
3. [Konfiguráció](#konfiguráció)
4. [Parancsok](#parancsok)
5. [Agensek bővítése](#agensek-bővítése)
6. [Plugin fejlesztés](#plugin-fejlesztés)
7. [Fejlesztői útmutató](#fejlesztői-útmutató)
8. [Licenc](#licenc)

---

## Mi Franz?

Franz egy Python 3.11+ alapú REPL (Read-Eval-Print Loop), amely:

- **LLM fallback lánc**: Ollama (helyi) → Ollama fallback modellek → Google Gemini → Claude
- **Streaming**: valós idejű token-by-token output Ollama streaminggel
- **Tool-hívások**: az LLM `\`\`\`tool {...} \`\`\`` blokkokkal hívhat bash-t, fájl I/O-t, git-et
- **Memória**: JSONL témafájlok, pillanatkép/visszaállítás, kulcsszó-keresés
- **Agensek**: specializált LLM-agensek (Developer, Debug) saját system prompttal
- **Biztonság**: whitelist, path traversal védelem, resource limit, privilege drop
- **Plugin rendszer**: plugins/ könyvtárból automatikusan betöltött hook-ok

---

## Telepítés

### Docker (ajánlott)

```bash
# Klónozás
git clone https://github.com/DömösAiTech/FranzAI.git
cd FranzAI

# Indítás (Ollama + Franz egy lépésben)
docker compose up -d

# Interaktív terminál megnyitása
docker compose exec franz python -m src.cli
```

### Helyi pip telepítés

```bash
# Python 3.11+ szükséges
git clone https://github.com/DömösAiTech/FranzAI.git
cd FranzAI

# Virtuális környezet (ajánlott)
python3 -m venv .venv
source .venv/bin/activate

# Telepítés (fejlesztői függőségekkel együtt)
pip install -e ".[dev]"

# Ollama szükséges (https://ollama.ai)
ollama pull jarvis-hu-coder:latest

# Indítás
python -m src.cli
# vagy
franz
```

---

## Konfiguráció

A konfiguráció a `config/franz.cfg` fájlban található (INI formátum).

```ini
[security]
# Whitelist-elt shell parancsok (run: prefix esetén)
whitelist = ls,cat,du,ps,top,netstat,ping,curl,wget,git,docker,kubectl,systemctl
cpu_soft = 5          # CPU másodperc soft limit (gyerek folyamatokra)
cpu_hard = 10         # CPU másodperc hard limit
mem_limit_mb = 200    # Memória limit (MB)
alert_webhook =       # Webhook URL biztonsági eseményekhez (opcionális)

[ollama]
url = http://localhost:11434,http://localhost:11435   # Több URL vesszővel elválasztva
default_model = jarvis-hu-coder:latest
fallback_models = jarvis-hu:latest,cronic:latest
timeout = 60

[gemini]
model = gemini-1.5-flash   # Gemini fallback modell

[agent]
max_tool_steps = 10    # Tool-hívási lépések maximuma
streaming = true       # Valós idejű streaming output

[DeveloperAgent]
display_name = Developer Agent
description = Python/Go/Node.js kód, Dockerfile, unit-test, Git
topic_prefix = dev_
model = jarvis-hu-coder:latest
temperature = 0.2

[DebugAgent]
display_name = Debug Agent
description = Log-elemzés, stack-trace, systemd, Docker/k8s debug
topic_prefix = debug_
model = jarvis-hu:latest
temperature = 0.1
```

Környezeti változók:

| Változó | Alapértelmezett | Leírás |
|---|---|---|
| `FRANZ_DIR` | `~/FranzAI` | Adatkönyvtár (memória, logok) |
| `ANTHROPIC_API_KEY` | – | Claude API kulcs (opcionális fallback) |
| `GOOGLE_API_KEY` | – | Gemini API kulcs (opcionális fallback) |

---

## Parancsok

### Meta-parancsok

| Parancs | Leírás |
|---|---|
| `/help` | Súgó megjelenítése |
| `/exit` vagy `/quit` | Kilépés |
| `/clear` | Képernyő törlése |
| `/diag` | Diagnosztika futtatása és megjelenítése |

### Téma-kezelés

| Parancs | Leírás |
|---|---|
| `/topic <név>` | Aktív témát vált (létrehozza, ha nem létezik) |
| `/topics` | Meglévő témák listája (aktív `*`-gal jelölve) |
| `/snapshot` | Aktuális téma mentése (`.jsonl.bak-DÁTUM` fájlba) |
| `/revert <bak_fájlnév>` | Visszaállítás egy korábban mentett backup-ból |
| `/search <kulcsszó>` | Kulcsszó-keresés az aktuális téma emlékezetében |

### Agensek

| Parancs | Leírás |
|---|---|
| `/agents` | Elérhető agensek listája (név, megjelenési név, leírás) |
| `/agent <Név> <feladat>` | Agens indítása megadott feladattal |

Példa:
```
Franz[default]> /agent DeveloperAgent Írj egy FastAPI CRUD végpontot users táblához
```

### Beépített eszközök

| Parancs | Leírás |
|---|---|
| `ls:<path>` | Könyvtár tartalom (FranzAI könyvtáron belül) |
| `cat:<path>` | Fájl olvasása (max 200 sor preview) |
| `du:<path>` | Lemezhasználat kiszámítása |
| `ps:<filter>` | Folyamatok listája, opcionális névszűrővel |
| `top` | CPU + RAM aktuális terhelés |
| `net:<host:port>` | Hálózati interfészek listája vagy port ellenőrzés |
| `svc:<action> <svc>` | systemctl művelet (pl. `svc:status nginx`) |
| `docker:<args>` | Docker parancs (pl. `docker:ps -a`) |
| `kubectl:<args>` | kubectl parancs (pl. `kubectl:get pods`) |
| `run:<cmd>` | Shell parancs futtatása (csak whitelist-en szereplők) |

### Bevitel különleges módok

| Mód | Aktiválás | Leírás |
|---|---|---|
| Folytatás | `\` sor végén | Következő sor az előző folytatása |
| Paste mód | `` ` `` `` ` `` `` ` `` önállóan | Többsoros szöveg beillesztése; `` ` `` `` ` `` `` ` ``-vel zárva |

---

## Agensek bővítése

1. Hozz létre egy új fájlt: `src/agents/my_agent.py`

```python
"""MyAgent: egyedi feladat-agens."""
from __future__ import annotations
import configparser
from src.agents.base_agent import BaseAgent

class MyAgent(BaseAgent):
    def __init__(self, cfg_section: str, config: configparser.ConfigParser) -> None:
        super().__init__(cfg_section, config)

    def system_prompt(self, task: str) -> str:
        return (
            "Te egy specializált MyAgent vagy.\n"
            f"Feladat: {task}"
        )
```

2. Add hozzá a `config/franz.cfg`-hez:

```ini
[MyAgent]
display_name = My Agent
description = Az én egyedi agensom
topic_prefix = my_
model = jarvis-hu-coder:latest
temperature = 0.3
```

3. Az AgentRegistry automatikusan betölti az újraindítás után.

Névkonvenció: a config szekció neve (`MyAgent`) → modul neve (`my_agent`) → osztály neve (`MyAgent`).

---

## Plugin fejlesztés

Hozz létre egy `.py` fájlt a `plugins/` könyvtárban:

```python
"""hello_plugin.py – Példa Franz plugin."""

def hook(event: str, args: str) -> bool:
    """
    event: az esemény neve (pl. 'input', 'before_llm', 'after_llm')
    args: az eseményhez tartozó szöveg
    Visszatér True-val, ha kezelte az eseményt (megakadályozza a további feldolgozást).
    """
    if event == "input" and args.startswith("hello"):
        print("Helló a plugin-tól!")
        return True  # Leállítja a feldolgozást
    return False
```

A pluginok automatikusan betöltődnek indításkor a `load_hooks()` hívással.
Hook esemény: `/hooks` paranccsal listázható.

---

## Fejlesztői útmutató

### Tesztek futtatása

```bash
# Csak unit tesztek
pytest tests/unit/ -v

# Coverage-szal
pytest tests/unit/ --cov=src --cov-report=term-missing

# Összes teszt (unit + integráció)
pytest tests/ -v
```

### Kód minőség

```bash
# Linting
ruff check src/ tests/

# Formázás ellenőrzése
black --check src/ tests/

# Automatikus javítás
ruff check --fix src/ tests/
black src/ tests/
```

### Pre-commit hook-ok

```bash
# Egyszeri telepítés
pre-commit install

# Manuális futtatás az összes fájlra
pre-commit run --all-files
```

### Docker fejlesztés

```bash
# Image újraépítése
docker compose build franz

# Logok megtekintése
docker compose logs -f franz

# Shell a containerben
docker compose exec franz bash

# Leállítás + cleanup
docker compose down -v
```

### CI/CD

A GitHub Actions workflow (`.github/workflows/ci.yml`) automatikusan fut:

- **push/PR esetén**: lint → pytest --cov → docker build
- **tag esetén** (`v*.*.*`): + push ghcr.io-ra

---

## Projekt struktúra

```
FranzAI/
├── src/
│   ├── cli.py              # Fő REPL belépési pont
│   ├── config.py           # Singleton ConfigParser
│   ├── security.py         # Whitelist, path guard, resource limit
│   ├── memory.py           # JSONL memória, snapshot, keresés
│   ├── llm.py              # Ollama/Gemini/Claude wrapper, StreamParser
│   ├── tools.py            # Tool végrehajtó, shell safe exec
│   ├── hooks.py            # Plugin hook rendszer
│   ├── diagnostics.py      # Diagnosztika
│   └── agents/
│       ├── __init__.py     # AgentRegistry
│       ├── base_agent.py   # BaseAgent ABC
│       ├── developer_agent.py
│       └── debug_agent.py
├── config/
│   └── franz.cfg           # Fő konfiguráció
├── plugins/                # Egyedi hook pluginok
├── tests/
│   ├── unit/               # pytest unit tesztek
│   └── integration/        # subprocess-alapú integráció tesztek
├── Dockerfile              # Multi-stage Docker build
├── docker-compose.yml      # Ollama + Franz stack
├── pyproject.toml          # Build + dependency definíció
├── .pre-commit-config.yaml # Pre-commit hook-ok
└── .github/workflows/
    └── ci.yml              # GitHub Actions CI/CD
```

---

## Licenc

MIT License – Copyright (c) 2026 DömösAiTech

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
