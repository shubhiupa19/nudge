#!/usr/bin/env bash
# setup_permissions.sh — Walk the user through macOS privacy grants required by Nudge.

set -euo pipefail

BOLD='\033[1m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
RESET='\033[0m'

echo ""
echo -e "${BOLD}Nudge — macOS Permissions Setup${RESET}"
echo "────────────────────────────────────────────"
echo ""
echo "Nudge reads your iMessage database and Contacts on-device."
echo "No data ever leaves your machine."
echo ""

# ── 1. Full Disk Access ────────────────────────────────────────────────────────
echo -e "${BOLD}1. Full Disk Access (required for chat.db)${RESET}"
echo ""
echo "   iMessage stores messages in:"
echo "   ~/Library/Messages/chat.db"
echo ""
echo "   macOS blocks access to this file unless your terminal app has"
echo "   Full Disk Access. You need to grant it ONCE — it persists."
echo ""

TERM_APP=""
PARENT_BUNDLE=$(osascript -e 'tell application "System Events" to get bundle identifier of first application process whose frontmost is true' 2>/dev/null || true)

case "$PARENT_BUNDLE" in
  "com.apple.Terminal")         TERM_APP="Terminal" ;;
  "com.googlecode.iterm2")      TERM_APP="iTerm" ;;
  "dev.warp.Warp-Stable")       TERM_APP="Warp" ;;
  "com.github.wez.wezterm")     TERM_APP="WezTerm" ;;
  "net.kovidgoyal.kitty")       TERM_APP="kitty" ;;
  *)                            TERM_APP="your terminal app" ;;
esac

echo -e "   ${YELLOW}Steps:${RESET}"
echo "   a) Open: System Settings → Privacy & Security → Full Disk Access"
echo "   b) Click the '+' button"
echo -e "   c) Add: ${BOLD}${TERM_APP}${RESET}"
echo "   d) Toggle it ON"
echo ""
echo "   Opening System Settings now…"
open "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles" 2>/dev/null || true
echo ""

read -r -p "   Press Enter once you've granted Full Disk Access… "

# Verify
if sqlite3 "$HOME/Library/Messages/chat.db" "SELECT 1 FROM message LIMIT 1;" &>/dev/null; then
  echo -e "   ${GREEN}✓ chat.db is readable${RESET}"
else
  echo -e "   ${RED}✗ chat.db still not readable.${RESET}"
  echo "     Make sure you toggled the switch ON and restarted your terminal."
fi

echo ""

# ── 2. Contacts Access ────────────────────────────────────────────────────────
echo -e "${BOLD}2. Contacts Access (optional, for display names)${RESET}"
echo ""
echo "   Nudge can resolve phone numbers to names from your Contacts app."
echo "   This is optional — it falls back to raw phone numbers if denied."
echo ""
echo "   macOS will show a permission dialog automatically the first time"
echo "   Nudge tries to look up a contact."
echo ""
echo "   To grant it now:"
echo "   System Settings → Privacy & Security → Contacts"
echo -e "   → Enable for ${BOLD}${TERM_APP}${RESET}"
echo ""

read -r -p "   Press Enter to continue… "

echo ""

# ── 3. Ollama ──────────────────────────────────────────────────────────────────
echo -e "${BOLD}3. Ollama (local LLM runtime)${RESET}"
echo ""
if command -v ollama &>/dev/null; then
  OLLAMA_VERSION=$(ollama --version 2>/dev/null || echo "installed")
  echo -e "   ${GREEN}✓ Ollama is installed${RESET} (${OLLAMA_VERSION})"
else
  echo -e "   ${RED}✗ Ollama not found${RESET}"
  echo ""
  echo "   Install it from: https://ollama.com"
  echo "   Or via Homebrew: brew install ollama"
  echo ""
fi

MODEL="${OLLAMA_MODEL:-llama3.1:8b}"
if command -v ollama &>/dev/null; then
  if ollama list 2>/dev/null | grep -q "$MODEL"; then
    echo -e "   ${GREEN}✓ Model '$MODEL' is pulled${RESET}"
  else
    echo -e "   ${YELLOW}⚠ Model '$MODEL' not found — pulling now…${RESET}"
    echo ""
    ollama pull "$MODEL"
    echo ""
    echo -e "   ${GREEN}✓ Model pulled${RESET}"
  fi
fi

echo ""
echo "────────────────────────────────────────────"
echo -e "${BOLD}Setup complete.${RESET}"
echo ""
echo "Run Nudge:"
echo "  python -m nudge"
echo ""
