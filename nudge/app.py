"""
Nudge menu bar app.

Runs the Flask API server in a daemon thread, polls for unanswered messages,
and spawns/terminates the pywebview window subprocess on demand.
"""
import AppKit
info = AppKit.NSBundle.mainBundle().infoDictionary()
info["LSUIElement"] = "1"

import atexit
import subprocess
import sys
import threading
from pathlib import Path

import rumps

from nudge.core import Nudge
from nudge import config

FLASK_PORT = 5005
_WINDOW_SCRIPT = Path(__file__).parent / "window.py"


class NudgeMenuBar(rumps.App):
    def __init__(self) -> None:
        super().__init__("💬", title="💬", menu=["Open Nudge"])
        self._nudge = Nudge()
        self._proc: subprocess.Popen | None = None

        # Start Flask server in a daemon thread.
        from nudge.server import run_server

        threading.Thread(target=run_server, args=(FLASK_PORT,), daemon=True).start()

        # Health check notification at launch.
        threading.Thread(target=self._initial_health_check, daemon=True).start()

        # Poll timer — refresh badge count at the configured interval.
        rumps.Timer(self._on_tick, config.POLL_INTERVAL_MINUTES * 60).start()
        threading.Thread(target=self._do_poll, daemon=True).start()

        atexit.register(self._cleanup)

    # ── Health ────────────────────────────────────────────────────────────────

    def _initial_health_check(self) -> None:
        status = self._nudge.check_health()
        if not status.db_accessible:
            rumps.notification(
                "Nudge — Setup Required",
                "Can't access iMessage database",
                "Open System Settings → Privacy & Security → Full Disk Access "
                "and enable your terminal app.",
            )
        elif not (status.ollama_running and status.model_available):
            err = status.ollama_error or f"Model '{status.model_name}' not available"
            rumps.notification("Nudge — Backend Unavailable", err, "")

    # ── Polling ───────────────────────────────────────────────────────────────

    def _on_tick(self, _) -> None:
        threading.Thread(target=self._do_poll, daemon=True).start()

    def _do_poll(self) -> None:
        try:
            msgs = self._nudge.get_unanswered()
            n = len(msgs)
            self.title = f"💬 {n}" if n else "💬"
        except Exception:
            pass

    # ── Window ────────────────────────────────────────────────────────────────

    @rumps.clicked("Open Nudge")
    def toggle_window(self, _) -> None:
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
            self._proc = None
            return
        self._proc = subprocess.Popen(
            [sys.executable, str(_WINDOW_SCRIPT), str(FLASK_PORT)]
        )

    # ── Cleanup ───────────────────────────────────────────────────────────────

    def _cleanup(self) -> None:
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()


def main() -> None:
    NudgeMenuBar().run()


if __name__ == "__main__":
    main()
