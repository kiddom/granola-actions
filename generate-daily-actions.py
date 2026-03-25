#!/usr/bin/env python3

"""
Daily action items generator.
Reads today's Granola meetings, extracts action items via Claude, posts to Slack.
"""

import json
import os
import re
import sys
import urllib.request
import urllib.error
from datetime import datetime, timezone, timedelta
from pathlib import Path


# ── Config ────────────────────────────────────────────────────────────────────

def _find_cache_file():
    granola_dir = Path.home() / "Library/Application Support/Granola"
    candidates = sorted(
        granola_dir.glob("cache-v*.json"),
        key=lambda p: int(re.search(r"v(\d+)", p.name).group(1)),
    )
    if not candidates:
        raise FileNotFoundError(f"No cache-v*.json found in {granola_dir}")
    return candidates[-1]


CACHE_FILE = _find_cache_file()
LOOKBACK_DAYS = int(os.environ.get("GRANOLA_LOOKBACK_DAYS", "1"))

ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
SLACK_BOT_TOKEN   = os.environ.get("SLACK_BOT_TOKEN", "")
SLACK_USER_ID     = os.environ.get("SLACK_USER_ID", "")   # your own Slack user ID


# ── Granola parsing (mirrors sync-granola.py) ─────────────────────────────────

def parse_date(date_str):
    if not date_str:
        return None
    try:
        return datetime.fromisoformat(date_str.replace("Z", "+00:00"))
    except Exception:
        return None


def prosemirror_to_markdown(node, depth=0):
    if not isinstance(node, dict):
        return ""
    node_type = node.get("type", "")
    children  = node.get("content", []) or []
    indent    = "  " * depth

    if node_type == "doc":
        return "\n".join(prosemirror_to_markdown(c, depth) for c in children).strip()
    elif node_type == "heading":
        level = node.get("attrs", {}).get("level", 3)
        text  = "".join(prosemirror_to_markdown(c, depth) for c in children)
        return f"{'#' * level} {text}"
    elif node_type == "paragraph":
        text = "".join(prosemirror_to_markdown(c, depth) for c in children)
        return text if text.strip() else ""
    elif node_type == "bulletList":
        return "\n".join(prosemirror_to_markdown(c, depth) for c in children)
    elif node_type == "listItem":
        parts = []
        for child in children:
            child_type = child.get("type", "")
            if child_type == "paragraph":
                text = "".join(prosemirror_to_markdown(c) for c in child.get("content", []))
                parts.append(f"{indent}- {text}")
            elif child_type == "bulletList":
                parts.append(prosemirror_to_markdown(child, depth + 1))
        return "\n".join(parts)
    elif node_type == "text":
        return node.get("text", "")
    elif node_type == "horizontalRule":
        return "---"
    return ""


def load_today_meetings(target_date):
    with open(CACHE_FILE) as f:
        raw = json.load(f)

    state     = raw["cache"]["state"]
    documents = state.get("documents", {})

    meetings = []
    for doc_id, doc in documents.items():
        if doc.get("deleted_at"):
            continue
        date_str = doc.get("created_at") or doc.get("updated_at")
        doc_date = parse_date(date_str)
        if not doc_date or doc_date.date() != target_date:
            continue

        title     = doc.get("title") or "Untitled Meeting"
        notes_doc = doc.get("notes")
        ai_notes  = prosemirror_to_markdown(notes_doc) if notes_doc else ""
        raw_notes = doc.get("notes_markdown") or ""
        notes     = "\n\n".join(filter(None, [ai_notes, raw_notes])).strip()

        meetings.append({
            "title": title,
            "time":  doc_date.strftime("%H:%M"),
            "notes": notes or "(no notes)",
        })

    meetings.sort(key=lambda m: m["time"])
    return meetings


# ── Claude extraction ─────────────────────────────────────────────────────────

SYSTEM_PROMPT = """\
You are an executive assistant extracting action items from a VP of Product's meeting notes.

For each meeting, identify:
1. TODOS — tasks the user explicitly needs to do
2. COMMITMENTS — things the user committed to deliver to others
3. DECISIONS — decisions the user needs to make or drive
4. OPEN QUESTIONS — unresolved questions or follow-ups that need answers

Rules:
- Be specific and actionable. "Follow up with Nick" is weak. "Follow up with Nick on AI researcher allocation timeline" is good.
- Include who is involved when it's clear from context.
- Skip anything already resolved in the notes.
- If a meeting has nothing actionable, omit it entirely — don't force items.
- Output only valid JSON, no markdown fences, no preamble.

Output schema:
{
  "date": "YYYY-MM-DD",
  "meetings": [
    {
      "title": "Meeting title",
      "time": "HH:MM",
      "todos": ["..."],
      "commitments": ["..."],
      "decisions": ["..."],
      "open_questions": ["..."]
    }
  ],
  "cross_meeting": ["items that span multiple meetings or are general"]
}

Omit any key whose array is empty.
"""


def extract_action_items(meetings, target_date):
    if not ANTHROPIC_API_KEY:
        raise ValueError("ANTHROPIC_API_KEY not set")

    meetings_text = ""
    for m in meetings:
        meetings_text += f"\n## {m['title']} ({m['time']})\n\n{m['notes']}\n"

    user_content = f"Date: {target_date}\n\nMeetings:\n{meetings_text}"

    payload = {
        "model":      "claude-sonnet-4-20250514",
        "max_tokens": 2000,
        "system":     SYSTEM_PROMPT,
        "messages":   [{"role": "user", "content": user_content}],
    }

    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data    = json.dumps(payload).encode(),
        headers = {
            "Content-Type":      "application/json",
            "x-api-key":         ANTHROPIC_API_KEY,
            "anthropic-version": "2023-06-01",
        },
        method="POST",
    )

    with urllib.request.urlopen(req) as resp:
        data = json.load(resp)

    raw = data["content"][0]["text"].strip()
    raw = re.sub(r"^```[a-z]*\n?", "", raw)
    raw = re.sub(r"\n?```$", "", raw)
    return json.loads(raw)


# ── Slack formatting & posting ────────────────────────────────────────────────

def format_slack_message(result, target_date):
    date_label = datetime.strptime(str(target_date), "%Y-%m-%d").strftime("%A, %B %-d")
    lines = [f"*Daily wrap-up — {date_label}*\n"]

    meetings = result.get("meetings", [])
    if not meetings and not result.get("cross_meeting"):
        lines.append("_Nothing actionable today._")
        return "\n".join(lines)

    LABELS = {
        "todos":          ("✅", "To-do"),
        "commitments":    ("🤝", "Committed to others"),
        "decisions":      ("🔀", "Decisions needed"),
        "open_questions": ("❓", "Open questions"),
    }

    for m in meetings:
        has_items = any(m.get(k) for k in LABELS)
        if not has_items:
            continue
        lines.append(f"*{m['title']}* _{m.get('time', '')}_")
        for key, (emoji, label) in LABELS.items():
            items = m.get(key, [])
            if items:
                lines.append(f"  {emoji} *{label}*")
                for item in items:
                    lines.append(f"    • {item}")
        lines.append("")

    cross = result.get("cross_meeting", [])
    if cross:
        lines.append("*Cross-meeting*")
        for item in cross:
            lines.append(f"  • {item}")
        lines.append("")

    return "\n".join(lines).strip()


def post_to_slack(text):
    if not SLACK_BOT_TOKEN:
        raise ValueError("SLACK_BOT_TOKEN not set")
    if not SLACK_USER_ID:
        raise ValueError("SLACK_USER_ID not set")

    # Open a DM channel with yourself
    open_payload = json.dumps({"users": SLACK_USER_ID}).encode()
    open_req = urllib.request.Request(
        "https://slack.com/api/conversations.open",
        data    = open_payload,
        headers = {
            "Content-Type":  "application/json",
            "Authorization": f"Bearer {SLACK_BOT_TOKEN}",
        },
        method="POST",
    )
    with urllib.request.urlopen(open_req) as resp:
        open_data = json.load(resp)

    if not open_data.get("ok"):
        raise RuntimeError(f"conversations.open failed: {open_data.get('error')}")

    channel_id = open_data["channel"]["id"]

    # Post the message
    msg_payload = json.dumps({
        "channel":  channel_id,
        "text":     text,
        "mrkdwn":   True,
        "unfurl_links": False,
    }).encode()

    msg_req = urllib.request.Request(
        "https://slack.com/api/chat.postMessage",
        data    = msg_payload,
        headers = {
            "Content-Type":  "application/json",
            "Authorization": f"Bearer {SLACK_BOT_TOKEN}",
        },
        method="POST",
    )
    with urllib.request.urlopen(msg_req) as resp:
        msg_data = json.load(resp)

    if not msg_data.get("ok"):
        raise RuntimeError(f"chat.postMessage failed: {msg_data.get('error')}")

    return channel_id


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    # Accept an optional date arg: python3 generate-daily-actions.py 2026-03-24
    if len(sys.argv) > 1:
        target_date = datetime.strptime(sys.argv[1], "%Y-%m-%d").date()
    else:
        target_date = datetime.now(timezone.utc).date()

    print(f"Loading meetings for {target_date}...")
    meetings = load_today_meetings(target_date)

    if not meetings:
        print("No meetings found for this date. Nothing to post.")
        return

    print(f"Found {len(meetings)} meeting(s): {[m['title'] for m in meetings]}")
    print("Calling Claude to extract action items...")

    result = extract_action_items(meetings, target_date)

    slack_text = format_slack_message(result, target_date)
    print("\n--- Slack message preview ---")
    print(slack_text)
    print("-----------------------------\n")

    channel_id = post_to_slack(slack_text)
    print(f"Posted to Slack DM (channel {channel_id})")


if __name__ == "__main__":
    main()

