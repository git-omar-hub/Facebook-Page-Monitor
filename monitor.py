```python
import json
import os
import sys
from pathlib import Path
from urllib.parse import quote

import requests

# ==========================================
# CONFIGURATION: Change only this URL
# ==========================================
PAGE_URL = "https://www.facebook.com/egy.mil.acd"

ACTOR_ID = "apify~facebook-posts-scraper"
STATE_FILE = Path("seen_posts.json")


def fail(message):
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def post_id(item):
    value = (
        item.get("postId")
        or item.get("post_id")
        or item.get("id")
        or item.get("feedbackId")
    )

    if value:
        return str(value)

    url = (
        item.get("url")
        or item.get("postUrl")
        or item.get("post_url")
    )

    return str(url) if url else None


def post_url(item):
    return (
        item.get("url")
        or item.get("postUrl")
        or item.get("post_url")
        or PAGE_URL
    )


def post_text(item):
    value = (
        item.get("text")
        or item.get("message")
        or item.get("caption")
        or ""
    )

    return str(value).strip() or "(No text; may be a photo or video post)"


def notify(topic, item):
    url = f"https://ntfy.sh/{quote(topic, safe='')}"

    body = (
        f"{post_text(item)}\n\n"
        f"Open post: {post_url(item)}"
    )

    headers = {
        "Title": "New Facebook Post",
        "Priority": "5",
        "Tags": "facebook,new",
        "Click": post_url(item),
    }

    response = requests.post(
        url,
        data=body.encode("utf-8"),
        headers=headers,
        timeout=30
    )

    response.raise_for_status()


def load_state():
    if not STATE_FILE.exists():
        return {
            "initialized": False,
            "pages": {}
        }

    try:
        state = json.loads(
            STATE_FILE.read_text(encoding="utf-8")
        )

        # Migration from the old state-file format
        if "pages" not in state:
            old_ids = state.get("seen_ids", [])

            state = {
                "initialized": False,
                "pages": {}
            }

            if old_ids:
                state["pages"][PAGE_URL] = {
                    "initialized": True,
                    "seen_ids": old_ids
                }

        return state

    except Exception:
        fail("Invalid seen_posts.json file.")


def save_state(state):
    STATE_FILE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )


def main():
    apify_token = os.environ.get("APIFY_TOKEN")
    ntfy_topic = os.environ.get("NTFY_TOPIC")

    if not apify_token:
        fail("Missing APIFY_TOKEN.")

    if not ntfy_topic:
        fail("Missing NTFY_TOPIC.")

    print(f"Checking Facebook page: {PAGE_URL}")

    endpoint = (
        f"https://api.apify.com/v2/acts/"
        f"{ACTOR_ID}/run-sync-get-dataset-items"
    )

    params = {
        "token": apify_token,
        "format": "json",
        "clean": "true"
    }

    payload = {
        "startUrls": [{"url": PAGE_URL}],
        "resultsLimit": 10
    }

    response = requests.post(
        endpoint,
        params=params,
        json=payload,
        timeout=300
    )

    if not response.ok:
        fail(
            f"Apify HTTP {response.status_code}: "
            f"{response.text[:1000]}"
        )

    data = response.json()

    if not isinstance(data, list):
        fail("Unexpected Apify response format.")

    posts = []

    for item in data:
        if not isinstance(item, dict):
            continue

        pid = post_id(item)

        if pid:
            posts.append((pid, item))

    if not posts:
        fail("No identifiable posts returned by Apify.")

    state = load_state()

    # Get state for the currently selected page
    page_state = state["pages"].get(PAGE_URL)

    # New page or first initialization
    if not page_state or not page_state.get("initialized"):

        state["pages"][PAGE_URL] = {
            "initialized": True,
            "seen_ids": [
                pid for pid, _ in posts
            ]
        }

        save_state(state)

        print(
            "New page initialized successfully. "
            "Existing posts will not trigger notifications."
        )

        return

    seen = set(
        str(x) for x in page_state.get("seen_ids", [])
    )

    new_posts = [
        (pid, item)
        for pid, item in posts
        if pid not in seen
    ]

    # Notify oldest to newest
    for pid, item in reversed(new_posts):

        notify(ntfy_topic, item)

        print(f"Notification sent for post {pid}")

    # Update saved IDs
    current_ids = [
        pid for pid, _ in posts
    ]

    merged = list(
        dict.fromkeys(current_ids + list(seen))
    )[:200]

    state["pages"][PAGE_URL] = {
        "initialized": True,
        "seen_ids": merged
    }

    save_state(state)

    print(f"Done. New posts: {len(new_posts)}")


if __name__ == "__main__":
    main()
```
