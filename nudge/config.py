import os
from dotenv import load_dotenv

load_dotenv()

BACKEND: str = os.getenv("BACKEND", "ollama")  # "ollama" or "claude"
MODEL: str = os.getenv("OLLAMA_MODEL", "llama3.1:8b")
OLLAMA_HOST: str = os.getenv("OLLAMA_HOST", "http://localhost:11434")
CLAUDE_MODEL: str = os.getenv("CLAUDE_MODEL", "claude-haiku-4-5")
POLL_INTERVAL_MINUTES: int = int(os.getenv("POLL_INTERVAL_MINUTES", "30"))
REPLY_THRESHOLD_MINUTES: int = int(os.getenv("REPLY_THRESHOLD_MINUTES", "60"))
_max_age_raw = os.getenv("MAX_AGE_HOURS", "48")
MAX_AGE_HOURS: int | None = None if _max_age_raw.strip().lower() == "0" else int(_max_age_raw)
INCLUDE_GROUP_CHATS: bool = os.getenv("INCLUDE_GROUP_CHATS", "false").lower() == "true"
BLOCKED_CONTACTS: set[str] = {
    c.strip() for c in os.getenv("BLOCKED_CONTACTS", "").split(",") if c.strip()
}

DB_PATH: str = os.path.expanduser("~/Library/Messages/chat.db")
STYLE_SAMPLE_PER_CONTACT: int = 50
STYLE_SAMPLE_GLOBAL: int = 100
STYLE_MIN_MESSAGES: int = 10
CONVERSATION_THREAD_LENGTH: int = 15
