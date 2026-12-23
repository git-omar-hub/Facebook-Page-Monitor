import json
import os
import sys
from pathlib import Path
from urllib.parse import quote

import requests

PAGE_URL = "https://www.facebook.com/egy.mil.acd"
ACTOR_ID = "apify~facebook-posts-scraper"
STATE_FILE = Path("seen_posts.json")

def fail(message):
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)

def post_id(item):
    value = item.get("postId") or item.get("post_id") or item.get("id") or item.get("feedbackId")
    if value:
        return str(value)
    url = item.get("url") or item.get("postUrl") or item.get("post_url")
    return str(url) if url else None

def post_url(item):
    return item.get("url") or item.get("postUrl") or item.get("post_url") or PAGE_URL

def post_text(item):
    value = item.get("text") or item.get("message") or item.get("caption") or ""
    return str(value).strip() or "(No text; may be a photo or video post)"

def notify(topic, item):
    url = f"https://ntfy.sh/{quote(topic, safe='')}"
    title = "New post on the academy page"
    body = f"{post_text(item)}\n\nOpen post: {post_url(item)}"
    headers = {
        "Title": title,
        "Priority": "5",
        "Tags": "facebook,new",
        "Click": post_url(item),
    }
    response = requests.post(url, data=body.encode("utf-8"), headers=headers, timeout=30)
    response.raise_for_status()

def main():
    apify_token = os.environ.get("APIFY_TOKEN")
    ntfy_topic = os.environ.get("NTFY_TOPIC")
    if not apify_token:
        fail("Add APIFY_TOKEN to GitHub Secrets.")
    if not ntfy_topic:
        fail("Add NTFY_TOPIC to GitHub Secrets.")

    # Apify actor input schema: startUrls + resultsLimit.
    endpoint = f"https://api.apify.com/v2/acts/{ACTOR_ID}/run-sync-get-dataset-items"
    params = {"token": apify_token, "format": "json", "clean": "true"}
    payload = {
        "startUrls": [{"url": PAGE_URL}],
        "resultsLimit": 1
    }

    print(f"Checking {PAGE_URL}")
    response = requests.post(endpoint, params=params, json=payload, timeout=300)
    if not response.ok:
        fail(f"Apify returned HTTP {response.status_code}: {response.text[:1000]}")
    data = response.json()
    if not isinstance(data, list):
        fail(f"Unexpected Apify response format: {type(data).__name__}")

    posts = []
    for item in data:
        if not isinstance(item, dict):
            continue
        pid = post_id(item)
        if pid:
            posts.append((pid, item))

    if not posts:
        fail("Apify returned no post with a clear ID. Check the run output in Apify before modifying the system.")

    state = {"initialized": False, "seen_ids": []}
    if STATE_FILE.exists():
        try:
            state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            fail("seen_posts.json is invalid; left unchanged to avoid duplicate notifications.")

    current_ids = [pid for pid, _ in posts]
    if not state.get("initialized"):
        state = {"initialized": True, "seen_ids": current_ids}
        STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        print("First run: saved the current latest post as baseline; no notification sent.")
        return

    seen = set(str(x) for x in state.get("seen_ids", []))
    new_posts = [(pid, item) for pid, item in posts if pid not in seen]

    # Actor returns newest first. Notify oldest-to-newest if multiple items are returned.
    for pid, item in reversed(new_posts):
        notify(ntfy_topic, item)
        print(f"Notification sent for post {pid}")

    # Keep a rolling set so the repository state remains small.
    merged = list(dict.fromkeys(current_ids + list(seen)))[:200]
    state = {"initialized": True, "seen_ids": merged}
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Done. New posts: {len(new_posts)}")

if __name__ == "__main__":
    main()
