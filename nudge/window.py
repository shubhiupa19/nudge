"""
Standalone pywebview window for Nudge.
Launched as a subprocess by app.py — runs pywebview on its own main thread.
"""
import sys
import time

import webview


class _WindowAPI:
    def __init__(self) -> None:
        self.win: webview.Window | None = None

    def close_window(self) -> None:
        if self.win:
            self.win.destroy()


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5005

    # Brief pause so Flask in the parent process is ready.
    time.sleep(0.4)

    x, y = None, None
    try:
        import AppKit

        screen = AppKit.NSScreen.mainScreen().frame()
        sw = int(screen.size.width)
        x = sw - 380 - 20
        y = 30  # just below the menu bar (pywebview y=0 is top of screen on macOS)
    except Exception:
        pass

    api = _WindowAPI()

    kwargs: dict = dict(
        title="Nudge",
        url=f"http://127.0.0.1:{port}/",
        width=380,
        height=520,
        frameless=True,
        on_top=True,
        background_color="#FDF6EE",
        js_api=api,
    )
    if x is not None:
        kwargs["x"] = x
        kwargs["y"] = y

    win = webview.create_window(**kwargs)
    api.win = win

    webview.start(debug=False)


if __name__ == "__main__":
    main()
