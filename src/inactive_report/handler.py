"""Cursor inactive users report Lambda – runs on schedule, posts to Slack."""

import json
import logging
import os
from datetime import datetime, timezone

import httpx
from httpx import HTTPStatusError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

BASE_URL = "https://api.cursor.com"
SECONDS_PER_DAY = 86_400


def get_config() -> tuple[str, str]:
    api_key = os.environ.get("CURSOR_API_KEY")
    webhook_url = os.environ.get("SLACK_WEBHOOK_URL")
    if not api_key:
        raise ValueError("CURSOR_API_KEY is not set")
    if not webhook_url:
        raise ValueError("SLACK_WEBHOOK_URL is not set")
    return api_key, webhook_url


def _cursor_headers(api_key: str) -> dict[str, str]:
    """Cursor API expects Bearer token (not Basic auth)."""
    return {"Authorization": f"Bearer {api_key}"}


def fetch_team_members(api_key: str) -> list[dict]:
    try:
        resp = httpx.get(
            f"{BASE_URL}/teams/members",
            headers=_cursor_headers(api_key),
            timeout=30.0,
        )
        resp.raise_for_status()
    except HTTPStatusError as e:
        if e.response.status_code == 401:
            raise ValueError(
                "Cursor API returned 401 – CURSOR_API_KEY may be invalid, expired, "
                "or lack team admin access. Check Cursor team settings for the correct API key."
            ) from e
        raise
    return resp.json().get("teamMembers", [])


def fetch_daily_usage(api_key: str, start_ts: int, end_ts: int) -> list[dict]:
    resp = httpx.post(
        f"{BASE_URL}/teams/daily-usage-data",
        headers=_cursor_headers(api_key),
        json={"startDate": start_ts, "endDate": end_ts},
        timeout=60.0,
    )
    resp.raise_for_status()
    return resp.json().get("data", [])


def compute_inactive(api_key: str, days: int) -> list[dict]:
    now = int(datetime.now(timezone.utc).timestamp())
    start_ts = now - days * SECONDS_PER_DAY
    end_ts = now

    members = fetch_team_members(api_key)
    active = [
        m
        for m in members
        if not m.get("isRemoved", False) and m.get("role") == "member"
    ]

    usage_rows = fetch_daily_usage(api_key, start_ts, end_ts)
    emails_with_usage = {row["email"] for row in usage_rows if row.get("email")}

    return [m for m in active if m.get("email") not in emails_with_usage]


def format_slack_message(days: int, inactive: list[dict]) -> dict:
    """Build a Slack payload with Block Kit for a cleaner layout."""
    user_lines = []
    for m in inactive:
        name = (m.get("name") or "").strip()
        email = (m.get("email") or "").strip()
        label = f"{name} ({email})".strip() or email or "(no email)"
        user_lines.append(f"• {label}")

    blocks = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": f"📊 No usage in the last {days} days", "emoji": True},
        },
        {"type": "divider"},
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": "\n".join(user_lines) if user_lines else "✅ _No inactive users in this period._",
            },
        },
        {
            "type": "context",
            "elements": [{"type": "mrkdwn", "text": f"👤 Total: *{len(inactive)}* user(s)"}],
        },
    ]
    # Fallback for notifications and accessibility
    summary = f"📊 Cursor inactive report: {len(inactive)} user(s) with no usage in the last {days} days."
    return {"text": summary, "blocks": blocks}


def post_to_slack(webhook_url: str, payload: dict) -> None:
    try:
        resp = httpx.post(webhook_url, json=payload, timeout=10.0)
        resp.raise_for_status()
    except HTTPStatusError as e:
        if e.response.status_code == 404:
            raise ValueError(
                "Slack webhook returned 404 – URL may be invalid or revoked. "
                "Create a new Incoming Webhook at https://api.slack.com/apps"
            ) from e
        raise


def lambda_handler(event: dict, context: object) -> dict:
    """Lambda entry. Event may include {"days": 7} or {"days": 30}."""
    try:
        days = int(event.get("days", 30))
    except (TypeError, ValueError):
        days = 30
    if days <= 0:
        days = 30

    api_key, webhook_url = get_config()
    logger.info("Running inactive report for last %s days", days)

    inactive = compute_inactive(api_key, days)
    message = format_slack_message(days, inactive)
    post_to_slack(webhook_url, message)

    logger.info("Posted to Slack: %s inactive user(s)", len(inactive))
    return {
        "statusCode": 200,
        "body": json.dumps({"days": days, "inactive_count": len(inactive)}),
    }
