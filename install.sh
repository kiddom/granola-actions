#!/bin/bash

# install.sh — sets up the daily Granola action items workflow

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
USERNAME="$(whoami)"
ENV_FILE="$HOME/.granola-actions-env"
PLIST_SRC="$SCRIPT_DIR/com.granola-actions.plist.template"
PLIST_DST="$HOME/Library/LaunchAgents/com.$USERNAME.granola-actions.plist"

echo "=== granola-actions install ==="
echo ""

# 0. Ask for preferred run time
while true; do
    echo "What time should the daily message be sent? (default: 9 AM)"
    echo "Enter a time like '9 AM', '8 AM', '10 AM', or '7:30 AM':"
    read -r TIME_INPUT

    # Default to 9 AM if blank
    if [[ -z "$TIME_INPUT" ]]; then
        TIME_INPUT="9 AM"
    fi

    # Parse hour and minute
    # Accepts formats: 9 AM, 9:30 AM, 10AM, 10:00AM (case-insensitive)
    if [[ "$TIME_INPUT" =~ ^([0-9]{1,2}):([0-9]{2})[[:space:]]*(AM|am|PM|pm)$ ]]; then
        RUN_HOUR="${BASH_REMATCH[1]}"
        RUN_MINUTE="${BASH_REMATCH[2]}"
        AMPM="${BASH_REMATCH[3]}"
    elif [[ "$TIME_INPUT" =~ ^([0-9]{1,2})[[:space:]]*(AM|am|PM|pm)$ ]]; then
        RUN_HOUR="${BASH_REMATCH[1]}"
        RUN_MINUTE="0"
        AMPM="${BASH_REMATCH[2]}"
    else
        echo "  ✗ Couldn't understand that. Try something like '9 AM' or '8:30 AM'."
        echo ""
        continue
    fi

    # Convert to 24-hour
    AMPM_UPPER="${AMPM^^}"
    if [[ "$AMPM_UPPER" == "PM" && "$RUN_HOUR" -ne 12 ]]; then
        RUN_HOUR=$(( RUN_HOUR + 12 ))
    elif [[ "$AMPM_UPPER" == "AM" && "$RUN_HOUR" -eq 12 ]]; then
        RUN_HOUR=0
    fi

    # Validate range
    if [[ "$RUN_HOUR" -lt 0 || "$RUN_HOUR" -gt 23 || "$RUN_MINUTE" -lt 0 || "$RUN_MINUTE" -gt 59 ]]; then
        echo "  ✗ That doesn't look like a valid time. Try again."
        echo ""
        continue
    fi

    # Format friendly label for confirmation
    DISPLAY_HOUR=$(( RUN_HOUR % 12 ))
    [[ "$DISPLAY_HOUR" -eq 0 ]] && DISPLAY_HOUR=12
    DISPLAY_AMPM="AM"
    [[ "$RUN_HOUR" -ge 12 ]] && DISPLAY_AMPM="PM"
    if [[ "$RUN_MINUTE" -eq 0 ]]; then
        DISPLAY_TIME="${DISPLAY_HOUR} ${DISPLAY_AMPM}"
    else
        DISPLAY_TIME="${DISPLAY_HOUR}:$(printf '%02d' $RUN_MINUTE) ${DISPLAY_AMPM}"
    fi

    echo "  → Scheduled for ${DISPLAY_TIME} on weekdays."
    echo ""
    break
done

# 1. Make scripts executable
chmod +x "$SCRIPT_DIR/generate-daily-actions.py"
chmod +x "$SCRIPT_DIR/generate-daily-actions.sh"
echo "✓ Scripts are executable"

# 2. Create or update env file
# Preserve existing values if the file already has them
EXISTING_TOKEN=""
EXISTING_USER_ID=""
if [[ -f "$ENV_FILE" ]]; then
    EXISTING_TOKEN=$(grep 'SLACK_BOT_TOKEN' "$ENV_FILE" | sed 's/.*SLACK_BOT_TOKEN="\(.*\)"/\1/' 2>/dev/null || echo "")
    EXISTING_USER_ID=$(grep 'SLACK_USER_ID' "$ENV_FILE" | sed 's/.*SLACK_USER_ID="\(.*\)"/\1/' 2>/dev/null || echo "")
fi

cat > "$ENV_FILE" <<EOF
# granola-actions environment variables
# Fill these in with your Slack credentials.

export SLACK_BOT_TOKEN="${EXISTING_TOKEN:-PASTE TOKEN HERE}"
export SLACK_USER_ID="${EXISTING_USER_ID:-PASTE SLACK USER ID HERE}"
EOF
chmod 600 "$ENV_FILE"

if [[ -n "$EXISTING_TOKEN" || -n "$EXISTING_USER_ID" ]]; then
    echo "✓ Updated $ENV_FILE — existing credentials preserved"
else
    echo "✓ Created $ENV_FILE — fill in your credentials"
fi

# 3. Install launchd plist with chosen time
sed \
    -e "s/YOUR_USERNAME/$USERNAME/g" \
    -e "s|/PATH/TO/granola-sync|$SCRIPT_DIR|g" \
    "$PLIST_SRC" \
| sed -e "s|\$(HOME)|$HOME|g" \
| awk -v hour="$RUN_HOUR" -v minute="$RUN_MINUTE" '
    /<key>Hour<\/key>/ { print; getline; print "            <integer>" hour "</integer>"; next }
    /<key>Minute<\/key>/ { print; getline; print "            <integer>" minute "</integer>"; next }
    { print }
' > "$PLIST_DST"

# Unload if already loaded (ignore error if not loaded)
launchctl unload "$PLIST_DST" 2>/dev/null || true
launchctl load "$PLIST_DST"
echo "✓ launchd job installed — will run weekdays at ${DISPLAY_TIME}"

# 4. Copy scripts to a fixed known location so the path is always predictable
INSTALL_DIR="$HOME/granola-actions"
mkdir -p "$INSTALL_DIR"
cp "$SCRIPT_DIR/generate-daily-actions.py" "$INSTALL_DIR/generate-daily-actions.py"
cp "$SCRIPT_DIR/generate-daily-actions.sh" "$INSTALL_DIR/generate-daily-actions.sh"
chmod +x "$INSTALL_DIR/generate-daily-actions.py"
chmod +x "$INSTALL_DIR/generate-daily-actions.sh"
echo "✓ Scripts installed to $INSTALL_DIR"

echo ""
echo "Setup complete. To test:"
echo "  python3 ~/granola-actions/generate-daily-actions.py"
echo ""
