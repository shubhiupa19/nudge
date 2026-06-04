from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import ollama

from nudge import config
from nudge.detector import UnansweredMessage
from nudge.style import StyleProfile

_PROMPT_TEMPLATE_PATH = Path(__file__).parent / "prompts" / "reply.txt"
_reply_cache: dict[int, "ReplySet"] = {}


class OllamaNotRunning(Exception):
    pass


class ModelNotPulled(Exception):
    def __init__(self, model: str) -> None:
        super().__init__(
            f"Model '{model}' is not available. Pull it with:\n\n"
            f"    ollama pull {model}\n"
        )
        self.model = model


@dataclass
class ReplySet:
    message_rowid: int
    quick: str      # [1] 1–5 words
    normal: str     # [2] 1–2 sentences
    engaged: str    # [3] continues the conversation


# ── Shared helpers ────────────────────────────────────────────────────────────

def _load_prompt_template() -> str:
    return _PROMPT_TEMPLATE_PATH.read_text(encoding="utf-8")


def _format_thread(msg: UnansweredMessage) -> str:
    lines = []
    for m in msg.conversation_thread:
        label = "[me]" if m.role == "me" else "[them]"
        lines.append(f"{label} {m.text}")
    return "\n".join(lines) if lines else f"[them] {msg.message_text}"


def _format_examples(examples: list[str]) -> str:
    return "\n".join(f"- {ex}" for ex in examples)


def _build_system_prompt(msg: UnansweredMessage, style: StyleProfile) -> str:
    template = _load_prompt_template()
    return template.format(
        contact_name=msg.display_name,
        time_elapsed=msg.time_elapsed_str,
        style_summary=style.summary,
        style_examples=_format_examples(style.example_messages),
        conversation_thread=_format_thread(msg),
    )


def _parse_replies(text: str) -> tuple[str, str, str]:
    slots: dict[int, str] = {}
    for line in text.strip().splitlines():
        line = line.strip()
        for i in (1, 2, 3):
            tag = f"[{i}]"
            if line.startswith(tag):
                slots[i] = line[len(tag):].strip()
                break
    if len(slots) < 3:
        lines = [l.strip() for l in text.strip().splitlines() if l.strip()]
        for i, line in enumerate(lines[:3], start=1):
            if i not in slots:
                slots[i] = line
    return (slots.get(1, ""), slots.get(2, ""), slots.get(3, ""))


# ── Ollama backend ────────────────────────────────────────────────────────────

def _check_ollama() -> None:
    try:
        models = ollama.list()
        available = {m["model"] for m in (models.get("models") or [])}
        bare = config.MODEL.split(":")[0]
        if not any(config.MODEL in m or bare in m for m in available):
            raise ModelNotPulled(config.MODEL)
    except ModelNotPulled:
        raise
    except Exception as e:
        if "Connection" in type(e).__name__ or "refused" in str(e).lower() or "connect" in str(e).lower():
            raise OllamaNotRunning(
                f"Cannot reach Ollama at {config.OLLAMA_HOST}. "
                "Start it with: ollama serve"
            ) from e
        raise OllamaNotRunning(f"Ollama check failed: {e}") from e


def _generate_ollama(system_prompt: str) -> str:
    _check_ollama()
    try:
        response = ollama.chat(
            model=config.MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": (
                        "Generate reply options for the last message in the thread. "
                        "Output ONLY the three lines, no preamble."
                    ),
                },
            ],
            options={"temperature": 0.7, "num_predict": 120},
        )
    except Exception as e:
        if "Connection" in type(e).__name__ or "refused" in str(e).lower():
            raise OllamaNotRunning("Lost connection to Ollama during inference.") from e
        raise
    return response["message"]["content"]


# ── Claude backend ────────────────────────────────────────────────────────────

def _generate_claude(system_prompt: str) -> str:
    import anthropic
    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from env
    response = client.messages.create(
        model=config.CLAUDE_MODEL,
        max_tokens=256,
        system=system_prompt,
        messages=[
            {
                "role": "user",
                "content": (
                    "Generate reply options for the last message in the thread. "
                    "Output ONLY the three lines, no preamble."
                ),
            }
        ],
    )
    return next(b.text for b in response.content if b.type == "text")


# ── Public API ────────────────────────────────────────────────────────────────

def generate_replies(msg: UnansweredMessage, style: StyleProfile) -> ReplySet:
    """Generate 3 style-matched reply suggestions using the configured backend."""
    if msg.message_rowid in _reply_cache:
        return _reply_cache[msg.message_rowid]

    system_prompt = _build_system_prompt(msg, style)

    if config.BACKEND == "claude":
        raw = _generate_claude(system_prompt)
    else:
        raw = _generate_ollama(system_prompt)

    quick, normal, engaged = _parse_replies(raw)
    result = ReplySet(message_rowid=msg.message_rowid, quick=quick, normal=normal, engaged=engaged)
    _reply_cache[msg.message_rowid] = result
    return result


def clear_cache() -> None:
    _reply_cache.clear()


def check_ollama_health() -> tuple[bool, bool, Optional[str]]:
    """Returns (ollama_running, model_available, error_message)."""
    try:
        models_response = ollama.list()
        models = models_response.get("models") or []
        available_names = [m.get("model", "") for m in models]
        bare = config.MODEL.split(":")[0]
        model_found = any(config.MODEL in name or bare in name for name in available_names)
        return True, model_found, None
    except Exception as e:
        if "Connection" in type(e).__name__ or "refused" in str(e).lower() or "connect" in str(e).lower():
            return False, False, str(e)
        return False, False, str(e)
