import argparse
import logging
import shutil
import sys
import traceback
from logging.handlers import RotatingFileHandler

from config.settings import ROOT, load
from core.assistant import Assistant
from providers.base import Provider, ProviderError
from providers.ollama import Ollama
from tools.local import APPS, SITES

LOG = logging.getLogger("APP")


def configure_logging(debug: bool) -> None:
    folder = ROOT / "data" / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        folder / "jarvis.log", maxBytes=512000, backupCount=3, encoding="utf-8"
    )
    logging.basicConfig(
        level=logging.DEBUG if debug else logging.INFO,
        format="%(asctime)s level=%(levelname)s category=%(name)s event=%(message)s",
        handlers=[handler],
    )


def diagnose(provider: Provider, model: str) -> bool:
    print("Python", sys.version.split()[0])
    print("Ollama CLI", "PASS" if shutil.which("ollama") else "WARNING - not on PATH")
    try:
        provider.health_check()
    except ProviderError as exc:
        print("Ollama API/model FAIL -", exc)
        LOG.warning("health_failed")
        return False
    print("Ollama API/model PASS -", model)
    return True


def terminal(assistant: Assistant) -> None:
    def approve(message, scopes=False):
        print(message)
        return "once" if input("Allow once? [y/N] ").lower() == "y" else "deny"

    assistant.agent.ask = approve
    print("JARVIS 3.2 | /help for commands | /exit to quit")
    while True:
        try:
            text = input("\nYou > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        if text.lower() in {"/exit", "exit", "quit", "/quit"}:
            break
        if text == "/help":
            print(
                "Try 'time', 'system info', or 'open' followed by one of these names."
            )
            print("Apps:", ", ".join(APPS), "\nSites:", ", ".join(SITES))
            print(
                "Try /override, normal mode, where am I, take a screenshot, or open Pokemon in YouTube."
            )
            print("/clear resets history. Ctrl+C interrupts a reply.")
            continue
        if text == "/clear":
            assistant.history.clear()
            print("History cleared.")
            continue
        print("JARVIS > ", end="", flush=True)
        try:
            for chunk in assistant.reply(text):
                print(chunk, end="", flush=True)
        except KeyboardInterrupt:
            print("\nCancelled.", end="")
            LOG.info("cancelled")
        except ProviderError as exc:
            print("\n", exc, sep="", end="")
            LOG.warning("provider_failure")
        except Exception as exc:
            LOG.error("request_failed type=%s", type(exc).__name__)
            if LOG.isEnabledFor(logging.DEBUG):
                LOG.debug(
                    "frames=%s",
                    [
                        (f.name, f.lineno)
                        for f in traceback.extract_tb(exc.__traceback__)
                    ],
                )
            print(
                "\nI couldn't complete that request. Check data/logs/jarvis.log.",
                end="",
            )
        print()
    print("\nGoodbye.")


def main() -> int:
    parser = argparse.ArgumentParser(description="JARVIS 3.2")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--text", action="store_true", help="terminal mode (default)")
    mode.add_argument("--desktop", action="store_true", help="start the tray assistant")
    parser.add_argument("--show", action="store_true", help="open desktop text input on startup")
    parser.add_argument("--doctor", action="store_true")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    try:
        settings = load()
        configure_logging(args.debug or settings.debug)
    except ValueError as exc:
        print("Configuration error:", exc)
        return 2
    except OSError:
        print("Check permissions for .env and data/logs.")
        return 2
    LOG.info("startup")
    if args.desktop:
        from ui.desktop import run

        return run(settings, show=args.show)
    provider = Ollama(settings.host, settings.model)
    try:
        ready = diagnose(provider, settings.model)
        if args.doctor:
            from ui.doctor import desktop_checks

            return int(not desktop_checks() or not ready)
        if not ready:
            print("Local commands still work. Chat retries on your next question.")
        from ui.preferences import Preferences

        assistant = Assistant(settings, provider)
        assistant.agent.prefs = Preferences.read()
        try:
            terminal(assistant)
        finally:
            if assistant.agent.browser:
                assistant.agent.browser.close()
    except KeyboardInterrupt:
        print("\nGoodbye.")
    finally:
        LOG.info("shutdown")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
