"""
CLI test harness for Nudge.

Usage:
    python -m nudge
    nudge            # if installed via pip
"""
import sys

from nudge.core import Nudge
from nudge.generator import OllamaNotRunning, ModelNotPulled
from nudge import config


def _print_health(nudge: Nudge) -> bool:
    status = nudge.check_health()

    if status.db_accessible:
        print("✓ chat.db accessible")
    else:
        print(f"✗ chat.db not accessible: {status.db_error}")
        print()
        print("Fix: grant Full Disk Access to your terminal app.")
        print("Run: bash scripts/setup_permissions.sh")

    if status.ollama_running and status.model_available:
        print(f"✓ Ollama running ({status.model_name})")
    elif status.ollama_running and not status.model_available:
        print(f"✗ Model '{status.model_name}' not pulled")
        print(f"  Fix: ollama pull {status.model_name}")
    else:
        print(f"✗ Ollama not running: {status.ollama_error}")
        print("  Fix: ollama serve")

    return status.db_accessible and status.ollama_running and status.model_available


def _truncate(text: str, max_len: int = 60) -> str:
    return text if len(text) <= max_len else text[:max_len - 1] + "…"


def main() -> None:
    nudge = Nudge()

    print()
    healthy = _print_health(nudge)
    print()

    if not healthy:
        sys.exit(1)

    messages = nudge.get_unanswered()

    if not messages:
        print("No unanswered messages found.")
        print(
            f"(threshold: {config.REPLY_THRESHOLD_MINUTES}min, "
            f"max age: {'all time' if config.MAX_AGE_HOURS is None else f'{config.MAX_AGE_HOURS}h'})"
        )
        return

    print(f"{len(messages)} unanswered message{'s' if len(messages) != 1 else ''}:\n")

    for i, msg in enumerate(messages, start=1):
        preview = _truncate(msg.message_text)
        print(f"  {i}. {msg.display_name} ({msg.time_elapsed_str}): \"{preview}\"")

    print()

    while True:
        choices = "/".join(str(i) for i in range(1, len(messages) + 1))
        try:
            raw = input(f"> Generate replies for? [{choices}] (or q to quit): ").strip()
        except EOFError:
            break

        if raw.lower() in ("q", "quit", "exit", ""):
            break

        try:
            choice = int(raw)
            if not 1 <= choice <= len(messages):
                raise ValueError
        except ValueError:
            print(f"  Enter a number between 1 and {len(messages)}.")
            continue

        selected = messages[choice - 1]
        print()
        print(f"Generating replies for {selected.display_name}…")

        try:
            reply_set = nudge.generate_replies(selected)
        except ModelNotPulled as e:
            print(f"\n✗ {e}")
            break
        except OllamaNotRunning as e:
            print(f"\n✗ {e}")
            break
        except Exception as e:
            print(f"\n✗ Error generating replies: {e}")
            continue

        print()
        if reply_set.quick:
            print(f"  [1] {reply_set.quick}")
        if reply_set.normal:
            print(f"  [2] {reply_set.normal}")
        if reply_set.engaged:
            print(f"  [3] {reply_set.engaged}")
        print()


if __name__ == "__main__":
    main()
