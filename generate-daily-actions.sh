#!/bin/bash

# Wrapper for generate-daily-actions.py
# Loads env vars from ~/.granola-actions-env and logs output.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_FILE="$SCRIPT_DIR/granola-actions.log"
ENV_FILE="$HOME/.granola-actions-env"

# Load secrets from env file if it exists
if [[ -f "$ENV_FILE" ]]; then
    # shellcheck disable=SC1090
    set -a
    source "$ENV_FILE"
    set +a
fi

{
    echo "=== $(date '+%Y-%m-%d %H:%M:%S') ==="
    python3 "$SCRIPT_DIR/generate-daily-actions.py" "$@"
    echo ""
} >> "$LOG_FILE" 2>&1

