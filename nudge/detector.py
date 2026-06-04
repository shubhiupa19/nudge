from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional

import re

from nudge import config
from nudge.contacts import lookup_name
from nudge.db import MessageDB, RawMessage

_SHORT_CODE_RE = re.compile(r"^\+?\d{5,6}$")


@dataclass
class ConversationMessage:
    role: str           # "me" | "them"
    text: str
    timestamp: datetime


@dataclass
class UnansweredMessage:
    chat_id: int
    handle_id: str                   # raw phone/email from the handle table
    display_name: str                # resolved contact name (or raw handle_id)
    message_text: str                # the unanswered message itself
    message_rowid: int               # unique DB ROWID — used as cache key
    timestamp: datetime              # when the message was sent
    time_elapsed_str: str            # human-readable, e.g. "2h ago"
    conversation_thread: list[ConversationMessage] = field(default_factory=list)


def _format_elapsed(dt: datetime) -> str:
    elapsed = datetime.utcnow() - dt
    total_seconds = elapsed.total_seconds()
    if total_seconds < 3600:
        mins = max(1, int(total_seconds / 60))
        return f"{mins}min ago"
    elif total_seconds < 86400:
        hours = int(total_seconds / 3600)
        return f"{hours}h ago"
    else:
        days = int(total_seconds / 86400)
        return f"{days}d ago"


def _message_text_or_placeholder(msg: RawMessage) -> Optional[str]:
    """Return message display text, or None if it should be skipped."""
    if msg.text and msg.text.strip():
        return msg.text.strip()
    if msg.has_attachment:
        return "[attachment]"
    return None


def _build_thread(raw_messages: list[RawMessage]) -> list[ConversationMessage]:
    thread: list[ConversationMessage] = []
    for m in raw_messages:
        text = _message_text_or_placeholder(m)
        if text is None:
            continue
        thread.append(ConversationMessage(
            role="me" if m.is_from_me else "them",
            text=text,
            timestamp=m.timestamp,
        ))
    return thread


def get_unanswered(db: MessageDB) -> list[UnansweredMessage]:
    """
    Return all conversations where the most recent real message is unanswered,
    sorted with the oldest (most overdue) first.
    """
    threshold = timedelta(minutes=config.REPLY_THRESHOLD_MINUTES)
    now = datetime.utcnow()

    raw_convos = db.get_recent_conversations()
    results: list[UnansweredMessage] = []

    for convo in raw_convos:
        msg = convo.latest_message

        # Skip group chats unless configured to include them.
        if convo.handle_count > 1 and not config.INCLUDE_GROUP_CHATS:
            continue

        # Must be from the other person.
        if msg.is_from_me:
            continue

        # Must have readable content.
        text = _message_text_or_placeholder(msg)
        if text is None or text == "[attachment]":
            # Attachment-only messages are surfaced only if we have text.
            # Pure "[attachment]" without any text is ambiguous — skip.
            if not (msg.text and msg.text.strip()):
                continue

        # Must be old enough to count as "unanswered".
        elapsed = now - msg.timestamp
        if elapsed < threshold:
            continue

        # Use the actual sender's handle; fall back to first chat handle for 1:1 chats.
        handle_id = convo.sender_handle or db.get_contact_handle(convo.chat_id) or convo.chat_identifier

        # Skip SMS short codes (5–6 digit automated senders).
        digits_only = re.sub(r"\D", "", handle_id)
        if _SHORT_CODE_RE.match(handle_id) or len(digits_only) in (5, 6):
            continue

        # Check blocklist.
        if handle_id in config.BLOCKED_CONTACTS:
            continue

        display_name = lookup_name(handle_id)

        # Build conversation thread.
        raw_thread = db.get_conversation_thread(convo.chat_id)
        thread = _build_thread(raw_thread)

        results.append(UnansweredMessage(
            chat_id=convo.chat_id,
            handle_id=handle_id,
            display_name=display_name,
            message_text=msg.text or "[attachment]",
            message_rowid=msg.rowid,
            timestamp=msg.timestamp,
            time_elapsed_str=_format_elapsed(msg.timestamp),
            conversation_thread=thread,
        ))

    # Sort: oldest unanswered first (most overdue).
    results.sort(key=lambda m: m.timestamp)
    return results
