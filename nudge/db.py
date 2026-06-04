import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from nudge import config

# Apple Core Data epoch starts 2001-01-01; Unix epoch starts 1970-01-01.
APPLE_EPOCH_OFFSET = 978307200  # seconds


def apple_ts_to_datetime(ts: int) -> datetime:
    if not ts:
        return datetime.utcfromtimestamp(0)
    return datetime.utcfromtimestamp(ts / 1e9 + APPLE_EPOCH_OFFSET)


def datetime_to_apple_ts(dt: datetime) -> int:
    unix = dt.timestamp()
    return int((unix - APPLE_EPOCH_OFFSET) * 1e9)


@dataclass
class RawMessage:
    rowid: int
    chat_id: int
    text: Optional[str]
    timestamp: datetime
    is_from_me: bool
    has_attachment: bool


@dataclass
class RawConversation:
    chat_id: int
    chat_identifier: str
    handle_count: int
    latest_message: RawMessage
    sender_handle: Optional[str] = None  # raw phone/email of the message sender


class MessageDB:
    def __init__(self, db_path: str = config.DB_PATH) -> None:
        self.db_path = db_path
        self._conn: Optional[sqlite3.Connection] = None

    def _connect(self) -> sqlite3.Connection:
        if self._conn is None:
            path = Path(self.db_path)
            if not path.exists():
                raise FileNotFoundError(
                    f"chat.db not found at {self.db_path}. "
                    "Grant Full Disk Access to your terminal app in "
                    "System Settings → Privacy & Security → Full Disk Access."
                )
            self._conn = sqlite3.connect(
                f"file:{self.db_path}?mode=ro",
                uri=True,
                timeout=5,
                check_same_thread=False,
            )
            self._conn.row_factory = sqlite3.Row
        return self._conn

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None

    def is_accessible(self) -> tuple[bool, Optional[str]]:
        try:
            conn = self._connect()
            conn.execute("SELECT 1 FROM message LIMIT 1")
            return True, None
        except FileNotFoundError as e:
            return False, str(e)
        except sqlite3.OperationalError as e:
            msg = str(e)
            if "unable to open" in msg:
                return False, (
                    "Permission denied — macOS is blocking access to chat.db. "
                    "Grant Full Disk Access to your terminal app: "
                    "System Settings → Privacy & Security → Full Disk Access"
                )
            return False, f"Database locked or unreadable: {e}"
        except Exception as e:
            return False, str(e)

    def get_recent_conversations(self) -> list[RawConversation]:
        """Return one RawConversation per chat, ordered by most recent message."""
        conn = self._connect()

        if config.MAX_AGE_HOURS is None:
            cutoff_clause = ""
            params: tuple = ()
        else:
            cutoff = datetime_to_apple_ts(
                datetime.utcnow() - timedelta(hours=config.MAX_AGE_HOURS)
            )
            cutoff_clause = "AND m.date > ?"
            params = (cutoff,)

        # Subquery picks the single most-recent real message per chat.
        query = f"""
        SELECT
            c.ROWID                         AS chat_id,
            c.chat_identifier,
            (SELECT COUNT(*) FROM chat_handle_join WHERE chat_id = c.ROWID)
                                            AS handle_count,
            m.ROWID                         AS message_id,
            m.text,
            m.date,
            m.is_from_me,
            m.cache_has_attachments         AS has_attachment,
            h_sender.id                     AS sender_handle
        FROM chat c
        JOIN chat_message_join cmj ON cmj.chat_id = c.ROWID
        JOIN message m ON m.ROWID = cmj.message_id
        LEFT JOIN handle h_sender ON h_sender.ROWID = m.handle_id
        WHERE m.ROWID = (
            SELECT cmj2.message_id
            FROM chat_message_join cmj2
            JOIN message m2 ON m2.ROWID = cmj2.message_id
            WHERE cmj2.chat_id = c.ROWID
              AND (m2.associated_message_type IS NULL OR m2.associated_message_type = 0)
            ORDER BY m2.date DESC, m2.ROWID DESC
            LIMIT 1
        )
        {cutoff_clause}
        ORDER BY m.date DESC
        """
        try:
            rows = conn.execute(query, params).fetchall()
        except sqlite3.OperationalError as e:
            raise sqlite3.OperationalError(f"Failed to query conversations: {e}") from e

        results: list[RawConversation] = []
        for row in rows:
            msg = RawMessage(
                rowid=row["message_id"],
                chat_id=row["chat_id"],
                text=row["text"],
                timestamp=apple_ts_to_datetime(row["date"]),
                is_from_me=bool(row["is_from_me"]),
                has_attachment=bool(row["has_attachment"]),
            )
            results.append(
                RawConversation(
                    chat_id=row["chat_id"],
                    chat_identifier=row["chat_identifier"],
                    handle_count=row["handle_count"],
                    latest_message=msg,
                    sender_handle=row["sender_handle"],
                )
            )
        return results

    def get_contact_handle(self, chat_id: int) -> Optional[str]:
        """Return the contact's raw phone/email identifier for a 1:1 chat."""
        conn = self._connect()
        query = """
        SELECT h.id
        FROM chat_handle_join chj
        JOIN handle h ON h.ROWID = chj.handle_id
        WHERE chj.chat_id = ?
        LIMIT 1
        """
        try:
            row = conn.execute(query, (chat_id,)).fetchone()
            return row["id"] if row else None
        except sqlite3.OperationalError:
            return None

    def get_conversation_thread(
        self,
        chat_id: int,
        limit: int = config.CONVERSATION_THREAD_LENGTH,
    ) -> list[RawMessage]:
        """Return the last `limit` messages for a chat, oldest first."""
        conn = self._connect()
        query = """
        SELECT
            m.ROWID         AS message_id,
            m.text,
            m.date,
            m.is_from_me,
            m.cache_has_attachments AS has_attachment
        FROM message m
        JOIN chat_message_join cmj ON cmj.message_id = m.ROWID
        WHERE cmj.chat_id = ?
          AND (m.associated_message_type IS NULL OR m.associated_message_type = 0)
        ORDER BY m.date DESC, m.ROWID DESC
        LIMIT ?
        """
        try:
            rows = conn.execute(query, (chat_id, limit)).fetchall()
        except sqlite3.OperationalError:
            return []

        messages = [
            RawMessage(
                rowid=row["message_id"],
                chat_id=chat_id,
                text=row["text"],
                timestamp=apple_ts_to_datetime(row["date"]),
                is_from_me=bool(row["is_from_me"]),
                has_attachment=bool(row["has_attachment"]),
            )
            for row in rows
        ]
        messages.reverse()  # return oldest-first
        return messages

    def get_sent_messages(
        self,
        chat_id: int,
        limit: int = config.STYLE_SAMPLE_PER_CONTACT,
    ) -> list[str]:
        """Return text of the user's last `limit` sent messages in a chat."""
        conn = self._connect()
        query = """
        SELECT m.text
        FROM message m
        JOIN chat_message_join cmj ON cmj.message_id = m.ROWID
        WHERE cmj.chat_id = ?
          AND m.is_from_me = 1
          AND m.text IS NOT NULL
          AND m.text != ''
          AND (m.associated_message_type IS NULL OR m.associated_message_type = 0)
        ORDER BY m.date DESC, m.ROWID DESC
        LIMIT ?
        """
        try:
            rows = conn.execute(query, (chat_id, limit)).fetchall()
            return [row["text"] for row in rows if row["text"]]
        except sqlite3.OperationalError:
            return []

    def get_global_sent_messages(
        self,
        limit: int = config.STYLE_SAMPLE_GLOBAL,
    ) -> list[str]:
        """Return text of the user's most recent sent messages across all chats."""
        conn = self._connect()
        query = """
        SELECT text
        FROM message
        WHERE is_from_me = 1
          AND text IS NOT NULL
          AND text != ''
          AND (associated_message_type IS NULL OR associated_message_type = 0)
        ORDER BY date DESC, ROWID DESC
        LIMIT ?
        """
        try:
            rows = conn.execute(query, (limit,)).fetchall()
            return [row["text"] for row in rows if row["text"]]
        except sqlite3.OperationalError:
            return []
