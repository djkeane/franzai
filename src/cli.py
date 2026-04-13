"""FranzAI – teljes interaktív REPL a terminálhoz. Belépési pont: main()."""

from __future__ import annotations

import datetime
import os
import pathlib
import platform
import subprocess
import sys
from typing import Dict, List, Optional

# ── readline (opcionális, graceful degradation) ────────────────────────────
try:
    import readline as _rl

    _HAS_READLINE = True
except ImportError:
    _HAS_READLINE = False

from src.config import cfg
from src.hooks import list_hooks, load_hooks, trigger_hook
from src.llm import (
    MAX_TOOL_STEPS,
    STREAM_OUTPUT,
    StreamParser,
    get_answer,
    ollama_chat,
    parse_tool_calls,
    strip_tool_blocks,
)
from src.memory import (
    get_active_topic,
    list_topics,
    load_topic_history,
    make_snapshot,
    revert_snapshot,
    save_memory,
    search_memory,
    set_active_topic,
    truncate_history,
)
from src.security import FRANZ_DIR, log_event
from src.tools import (
    cat_file,
    disk_usage,
    docker_cmd,
    exec_shell_safe,
    exec_tool,
    kubectl_cmd,
    list_directory,
    network_info,
    process_list,
    system_status,
)

# ── ASCII Banner ───────────────────────────────────────────────────────────
_BANNER = r"""
 ███████╗██████╗  █████╗ ███╗   ██╗███████╗     █████╗ ██╗
 ██╔════╝██╔══██╗██╔══██╗████╗  ██║╚══███╔╝    ██╔══██╗██║
 █████╗  ██████╔╝███████║██╔██╗ ██║  ███╔╝     ███████║██║
 ██╔══╝  ██╔══██╗██╔══██║██║╚██╗██║ ███╔╝      ██╔══██║██║
 ██║     ██║  ██║██║  ██║██║ ╚████║███████╗    ██║  ██║██║
 ╚═╝     ╚═╝  ╚═╝╚═╝  ╚═╝╚═╝  ╚═══╝╚══════╝    ╚═╝  ╚═╝╚═╝
   FranzAI v4.0 – DömösAiTech 2026  |  Agentic Terminal AI
"""

_HISTORY_FILE = pathlib.Path.home() / ".franz_history"
_DEFAULT_MODEL = cfg.get("ollama", "default_model", fallback="jarvis-hu-coder:latest")


# ── Readline setup ─────────────────────────────────────────────────────────

def setup_readline() -> None:
    """Beállítja a readline history-t és a Tab-kiegészítést."""
    if not _HAS_READLINE:
        return
    try:
        _rl.read_history_file(str(_HISTORY_FILE))
    except FileNotFoundError:
        pass
    _rl.set_history_length(1000)

    commands = [
        "/help", "/exit", "/quit", "/topic", "/topics", "/snapshot", "/revert",
        "/search", "/agent", "/agents", "/hooks", "/diag", "/clear",
        "ls:", "cat:", "du:", "ps:", "top", "net:", "svc:", "docker:", "kubectl:", "run:",
    ]

    def _completer(text: str, state: int) -> Optional[str]:
        matches = [c for c in commands if c.startswith(text)]
        return matches[state] if state < len(matches) else None

    _rl.set_completer(_completer)
    _rl.parse_and_bind("tab: complete")


def _save_history() -> None:
    if _HAS_READLINE:
        try:
            _rl.write_history_file(str(_HISTORY_FILE))
        except Exception:
            pass


# ── Input helpers ──────────────────────────────────────────────────────────

def get_input(prompt: str) -> str:
    """
    Többsoros bevitel:
      - sor végén '\\' -> folytatás következő sorban
      - '```' -> paste mód (addig olvas, amíg újabb '```' nem érkezik)
    """
    try:
        line = input(prompt)
    except (KeyboardInterrupt, EOFError):
        return "/exit"

    # Paste mód
    if line.strip() == "```":
        print("  [paste mód – zárd '```'-vel]")
        lines: List[str] = []
        while True:
            try:
                chunk = input()
            except (KeyboardInterrupt, EOFError):
                break
            if chunk.strip() == "```":
                break
            lines.append(chunk)
        return "\n".join(lines)

    # Folytatásos bevitel
    parts = [line]
    while parts[-1].endswith("\\"):
        parts[-1] = parts[-1][:-1]
        try:
            parts.append(input("... "))
        except (KeyboardInterrupt, EOFError):
            break
    return "\n".join(parts)


# ── System prompt builder ──────────────────────────────────────────────────

def _git_branch() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        branch = result.stdout.strip()
        return branch if branch else "none"
    except Exception:
        return "none"


def _cpu_ram() -> str:
    try:
        import psutil

        cpu = psutil.cpu_percent(interval=0.1)
        ram = psutil.virtual_memory()
        return f"CPU {cpu:.0f}%  RAM {ram.percent:.0f}% ({ram.used // 1_048_576} MB / {ram.total // 1_048_576} MB)"
    except Exception:
        return "CPU/RAM info unavailable"


def build_system_prompt(topic: str) -> str:
    """System prompt generálása: dátum, CWD, git branch, CPU/RAM injektálva."""
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cwd = os.getcwd()
    branch = _git_branch()
    hw = _cpu_ram()
    return (
        "Te vagy Franz, a DömösAiTech 2026 intelligens terminál-asszisztense.\n"
        "Magyarul válaszolsz, tömören és pontosan.\n"
        "Tool-híváshoz ```tool\\n{...}\\n``` blokkot használj.\n\n"
        f"Dátum/idő: {now}\n"
        f"Téma:      {topic}\n"
        f"CWD:       {cwd}\n"
        f"Git ág:    {branch}\n"
        f"Rendszer:  {hw}\n"
        f"Platform:  {platform.system()} {platform.release()}"
    )


# ── Agent loop ─────────────────────────────────────────────────────────────

def agent_loop(
    messages: List[Dict],
    tools_exec_fn=exec_tool,
    model: str = _DEFAULT_MODEL,
    stream: bool = STREAM_OUTPUT,
) -> str:
    """
    Streaming + tool-call agent hurok, max MAX_TOOL_STEPS iteráció.
    Visszaadja az utolsó teljes szöveges választ.
    """
    step = 0
    final_text = ""

    while step < MAX_TOOL_STEPS:
        step += 1
        parser = StreamParser()

        if stream:
            try:
                resp = ollama_chat(model, messages, stream=True)
                if resp is None:
                    raise ConnectionError("Null response from Ollama")
                for raw_line in resp.iter_lines():  # type: ignore[union-attr]
                    if not raw_line:
                        continue
                    import json as _json

                    try:
                        obj = _json.loads(raw_line)
                    except Exception:
                        continue
                    chunk = obj.get("message", {}).get("content", "")
                    printable = parser.feed(chunk)
                    if printable:
                        print(printable, end="", flush=True)
                    if obj.get("done"):
                        break
                remainder = parser.flush()
                if remainder:
                    print(remainder, end="", flush=True)
                print()  # newline után
            except Exception as exc:
                log_event("STREAM_ERROR", str(exc))
                # nem-streaming fallback
                answer = get_answer(messages)
                print(answer)
                final_text = answer
                break
        else:
            answer = get_answer(messages)
            print(answer)
            parser.text_parts = [answer]
            parser.tool_calls = parse_tool_calls(answer)

        full = parser.full_text if stream else answer  # type: ignore[possibly-undefined]
        final_text = strip_tool_blocks(full)
        tool_calls = parser.tool_calls if stream else parse_tool_calls(full)  # type: ignore[possibly-undefined]

        if not tool_calls:
            break  # nincs több tool-hívás

        messages.append({"role": "assistant", "content": full})

        for tc in tool_calls:
            name = tc.get("tool", tc.get("name", ""))
            args = tc.get("args", tc.get("arguments", {}))
            log_event("TOOL_CALL", f"{name}({args})")
            result = tools_exec_fn(name, args)
            tool_msg = f"[Tool: {name}]\n{result}"
            print(f"\033[33m{tool_msg}\033[0m")
            messages.append({"role": "user", "content": tool_msg})

    return final_text


# ── Parancs kezelők ────────────────────────────────────────────────────────

def _print_help() -> None:
    help_text = """
\033[1mFranzAI – Parancsok\033[0m

  /help               Ez a súgó
  /exit | /quit       Kilépés
  /clear              Képernyő törlése
  /diag               Diagnosztika futtatása

\033[1mTéma-kezelés:\033[0m
  /topic <név>        Aktív témát vált (létrehozza ha nem létezik)
  /topics             Meglévő témák listája
  /snapshot           Aktuális téma pillanatkép mentése
  /revert <bak>       Visszaállítás backup fájlból
  /search <kulcsszó>  Keresés az emlékezetben

\033[1mAgensek:\033[0m
  /agents             Elérhető agensek listája
  /agent <név> <feladat>  Agens indítása feladattal

\033[1mBeépített eszközök:\033[0m
  ls:<path>           Könyvtár tartalom (FranzAI-n belül)
  cat:<path>          Fájl olvasása
  du:<path>           Lemezhasználat
  ps:<filter>         Folyamatok listája
  top                 Rendszer-terhelés
  net:<host:port>     Hálózati info / port ellenőrzés
  svc:<action> <svc>  systemctl művelet
  docker:<args>       Docker parancs
  kubectl:<args>      kubectl parancs
  run:<cmd>           Shell parancs (fehérlistán szereplők)

\033[1mPlugin hook-ok:\033[0m  """ + ", ".join(list_hooks() or ["(nincs betöltve)"]) + """

  Minden egyéb szöveg: LLM-nek küldve.
"""
    print(help_text)


def handle_tool_commands(user_input: str) -> bool:
    """
    Beépített parancsok kezelése (ls:, cat:, du:, ps:, top, net:, svc:, docker:, kubectl:, run:).
    Visszaadja True-t ha kezelte, False-t ha nem.
    """
    stripped = user_input.strip()

    if stripped.startswith("ls:"):
        path = stripped[3:].strip() or "."
        print(list_directory(path))
        log_event("CMD", f"ls:{path}")
        return True

    if stripped.startswith("cat:"):
        path = stripped[4:].strip()
        print(cat_file(path))
        log_event("CMD", f"cat:{path}")
        return True

    if stripped.startswith("du:"):
        path = stripped[3:].strip() or "."
        print(disk_usage(path))
        log_event("CMD", f"du:{path}")
        return True

    if stripped.startswith("ps:"):
        filt = stripped[3:].strip()
        print(process_list(filt))
        log_event("CMD", f"ps:{filt}")
        return True

    if stripped == "top":
        print(_cpu_ram())
        log_event("CMD", "top")
        return True

    if stripped.startswith("net:"):
        target = stripped[4:].strip()
        print(network_info(target))
        log_event("CMD", f"net:{target}")
        return True

    if stripped.startswith("svc:"):
        rest = stripped[4:].strip().split(None, 1)
        if len(rest) == 2:
            print(system_status(rest[0], rest[1]))
        else:
            print("[ERROR] Használat: svc:<action> <service_name>")
        log_event("CMD", f"svc:{stripped[4:]}")
        return True

    if stripped.startswith("docker:"):
        args = stripped[7:].strip()
        print(docker_cmd(args))
        log_event("CMD", f"docker:{args}")
        return True

    if stripped.startswith("kubectl:"):
        args = stripped[8:].strip()
        print(kubectl_cmd(args))
        log_event("CMD", f"kubectl:{args}")
        return True

    if stripped.startswith("run:"):
        cmd = stripped[4:].strip()
        print(exec_shell_safe(cmd))
        log_event("CMD", f"run:{cmd}")
        return True

    return False


def handle_topic_commands(user_input: str, history: List[Dict]) -> bool:
    """
    Téma-kezelő parancsok (/topic, /topics, /snapshot, /revert, /search).
    Visszaadja True-t ha kezelte.
    """
    stripped = user_input.strip()

    if stripped.startswith("/topic "):
        new_topic = stripped[7:].strip()
        if new_topic:
            set_active_topic(new_topic)
            history.clear()
            history.extend(load_topic_history(new_topic))
            print(f"Téma váltva: \033[92m{new_topic}\033[0m ({len(history)} bejegyzés betöltve)")
            log_event("TOPIC_SWITCH", new_topic)
        else:
            print(f"Aktív téma: \033[92m{get_active_topic()}\033[0m")
        return True

    if stripped == "/topics":
        topics = list_topics()
        if topics:
            for t in topics:
                marker = " *" if t == get_active_topic() else ""
                print(f"  {t}{marker}")
        else:
            print("  (nincs téma)")
        return True

    if stripped == "/snapshot":
        topic = get_active_topic()
        bak = make_snapshot(topic)
        if bak:
            print(f"Pillanatkép mentve: {bak}")
        else:
            print("Nincs mit menteni.")
        return True

    if stripped.startswith("/revert "):
        bak_name = stripped[8:].strip()
        topic = get_active_topic()
        if revert_snapshot(topic, bak_name):
            history.clear()
            history.extend(load_topic_history(topic))
            print(f"Visszaállítva: {bak_name}")
        else:
            print(f"[ERROR] Backup nem található: {bak_name}")
        return True

    if stripped.startswith("/search "):
        query = stripped[8:].strip()
        topic = get_active_topic()
        results = search_memory(topic, query)
        if results:
            for r in results:
                print(f"  [{r.get('role','?')}] {r.get('timestamp','')[:19]}  {r.get('content','')[:120]}")
        else:
            print("  (nincs találat)")
        return True

    return False


def handle_agent_commands(user_input: str, history: List[Dict], registry) -> bool:
    """
    Agens-kezelő parancsok (/agents, /agent <név> <feladat>).
    Visszaadja True-t ha kezelte.
    """
    stripped = user_input.strip()

    if stripped == "/agents":
        agents = registry.list()
        if agents:
            print(f"\n{'Név':<20}  {'Megjelenési név':<25}  Leírás")
            print("-" * 80)
            for name, display, desc in agents:
                print(f"  {name:<18}  {display:<25}  {desc}")
        else:
            print("  (nincs betöltött agens)")
        print()
        return True

    if stripped.startswith("/agent "):
        rest = stripped[7:].strip()
        parts = rest.split(None, 1)
        if len(parts) < 2:
            print("[ERROR] Használat: /agent <AgentNév> <feladat leírása>")
            return True
        agent_name, task = parts[0], parts[1]
        agent = registry.get(agent_name)
        if agent is None:
            print(f"[ERROR] Ismeretlen agens: {agent_name!r}")
            print(f"  Elérhető: {[n for n, _, _ in registry.list()]}")
            return True

        topic = get_active_topic()
        sys_prompt = agent.system_prompt(task)  # type: ignore[attr-defined]
        messages: List[Dict] = [{"role": "system", "content": sys_prompt}]
        messages += truncate_history(history)
        messages.append({"role": "user", "content": task})

        print(f"\n\033[94m[{agent.display_name}]\033[0m {task}\n")  # type: ignore[attr-defined]
        answer = agent_loop(messages, model=agent.model)  # type: ignore[attr-defined]

        save_memory(topic, "user", f"[{agent_name}] {task}")
        save_memory(topic, "assistant", answer)
        history.append({"role": "user", "content": task})
        history.append({"role": "assistant", "content": answer})
        log_event("AGENT_RUN", f"{agent_name}: {task[:80]}")
        return True

    return False


# ── Main REPL ──────────────────────────────────────────────────────────────

def main() -> None:
    """FranzAI főhurok."""
    # Init
    setup_readline()
    load_hooks()

    # Lazy import az AgentRegistry-hoz (elkerüli a körkörös importot induláskor)
    from src.agents import AgentRegistry

    registry = AgentRegistry()

    topic = get_active_topic()
    history: List[Dict] = list(truncate_history(load_topic_history(topic)))

    print(_BANNER)
    print(f"  Téma: \033[92m{topic}\033[0m  |  Agensek: {len(registry.list())}  |  Hook-ok: {len(list_hooks())}")
    print("  Írd: \033[1m/help\033[0m a parancsokért, \033[1m/exit\033[0m a kilépéshez.\n")
    log_event("SESSION_START", f"topic={topic}")

    # Diagnosztika futtatása (csendes, ha OK)
    try:
        from src.diagnostics import run_diagnostics

        diag_result = run_diagnostics()
        if diag_result and any(not v.get("ok") for v in diag_result.values() if isinstance(v, dict)):
            print("\033[33m[DIAG] Figyelmeztetés: egyes diagnosztikák nem OK-k. /diag paranccsal nézheted meg.\033[0m\n")
    except Exception:
        pass

    while True:
        try:
            current_topic = get_active_topic()
            prompt_str = f"\033[96mFranz\033[0m[\033[92m{current_topic}\033[0m]> "
            user_input = get_input(prompt_str)
        except (KeyboardInterrupt, EOFError):
            print("\nViszlát!")
            _save_history()
            log_event("SESSION_END", "KeyboardInterrupt")
            sys.exit(0)

        stripped = user_input.strip()
        if not stripped:
            continue

        # ── Meta-parancsok ──────────────────────────────────────
        if stripped in ("/exit", "/quit"):
            print("Viszlát!")
            _save_history()
            log_event("SESSION_END", "exit")
            sys.exit(0)

        if stripped in ("/help", "help"):
            _print_help()
            continue

        if stripped == "/clear":
            os.system("clear" if os.name != "nt" else "cls")
            continue

        if stripped == "/diag":
            try:
                from src.diagnostics import run_diagnostics

                result = run_diagnostics()
                import json as _json

                print(_json.dumps(result, indent=2, ensure_ascii=False))
            except Exception as exc:
                print(f"[ERROR] Diagnosztika: {exc}")
            continue

        # ── Agens parancsok ─────────────────────────────────────
        if handle_agent_commands(stripped, history, registry):
            continue

        # ── Téma parancsok ─────────────────────────────────────
        if handle_topic_commands(stripped, history):
            continue

        # ── Beépített eszközök ──────────────────────────────────
        if handle_tool_commands(stripped):
            continue

        # ── Plugin hook-ok ──────────────────────────────────────
        if trigger_hook("input", stripped):
            continue

        # ── LLM chat ────────────────────────────────────────────
        topic = get_active_topic()
        sys_prompt = build_system_prompt(topic)
        messages: List[Dict] = [{"role": "system", "content": sys_prompt}]
        messages += truncate_history(history)
        messages.append({"role": "user", "content": stripped})

        log_event("USER_INPUT", stripped[:200])
        save_memory(topic, "user", stripped)

        print()
        answer = agent_loop(messages)
        print()

        save_memory(topic, "assistant", answer)
        history.append({"role": "user", "content": stripped})
        history.append({"role": "assistant", "content": answer})
        log_event("ASSISTANT_REPLY", answer[:200])

        _save_history()


if __name__ == "__main__":
    main()
