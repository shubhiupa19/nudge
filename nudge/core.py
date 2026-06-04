"""
Public API for Nudge. This is the only interface the UI layer needs.

    nudge = Nudge()
    status = nudge.check_health()
    messages = nudge.get_unanswered()
    replies = nudge.generate_replies(messages[0])
"""
from dataclasses import dataclass
from typing import Optional

from nudge import config
from nudge.db import MessageDB
from nudge.detector import UnansweredMessage, get_unanswered
from nudge.generator import ReplySet, generate_replies, check_ollama_health
from nudge.style import extract_style


@dataclass
class HealthStatus:
    db_accessible: bool
    ollama_running: bool
    model_available: bool
    db_error: Optional[str]
    ollama_error: Optional[str]
    model_name: str


class Nudge:
    def __init__(self) -> None:
        self._db = MessageDB()

    def check_health(self) -> HealthStatus:
        """Check: chat.db readable? LLM backend reachable? Model available?"""
        db_ok, db_err = self._db.is_accessible()

        if config.BACKEND == "claude":
            try:
                import anthropic
                anthropic.Anthropic().models.retrieve(config.CLAUDE_MODEL)
                ollama_ok, model_ok, ollama_err = True, True, None
            except Exception as e:
                ollama_ok, model_ok, ollama_err = False, False, str(e)
            model_name = f"{config.CLAUDE_MODEL} (Claude API)"
        else:
            ollama_ok, model_ok, ollama_err = check_ollama_health()
            model_name = config.MODEL

        return HealthStatus(
            db_accessible=db_ok,
            ollama_running=ollama_ok,
            model_available=model_ok,
            db_error=db_err,
            ollama_error=ollama_err,
            model_name=model_name,
        )

    def get_unanswered(self) -> list[UnansweredMessage]:
        """Return all unanswered conversations, sorted oldest-unanswered first."""
        return get_unanswered(self._db)

    def generate_replies(self, message: UnansweredMessage) -> ReplySet:
        """Generate 3 style-matched reply suggestions for a given unanswered message."""
        style = extract_style(self._db, message.chat_id)
        return generate_replies(message, style)

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> "Nudge":
        return self

    def __exit__(self, *_) -> None:
        self.close()
