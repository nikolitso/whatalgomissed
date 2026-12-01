"""Fetch recent posts of the next accounts on the Instagram engagement list.

Usage (in the Action):  python scripts/engagement_fetch.py [--count=8]

Uses Instagram's business_discovery API (reads public creator/business accounts with our own
token), so it runs in the cloud without a browser. Writes content/engagement/queue.json:
the next `count` active accounts not yet in progress.json, each with its 3 latest posts.
A cloud Claude routine then drafts comments from this file. Nothing is posted here.
Needs INSTAGRAM_TOKEN and INSTAGRAM_USER_ID.
"""
import json
import sys
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from instagram_post import USER_ID, call  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "content" / "engagement"
INACTIVE_DAYS = 120


def recent_posts(username):
    fields = (f"business_discovery.username({username})"
              "{username,followers_count,media_count,media.limit(6)"
              "{caption,permalink,timestamp,comments_count,like_count,media_product_type}}")
    bd = call(USER_ID, {"fields": fields})["business_discovery"]
    return bd


def main():
    count = next((int(a.split("=")[1]) for a in sys.argv if a.startswith("--count=")), 8)
    accounts = json.loads((DIR / "accounts.json").read_text(encoding="utf-8"))
    progress = json.loads((DIR / "progress.json").read_text(encoding="utf-8"))
    done = {d["account"] for d in progress["done"]}
    now = datetime.now(timezone.utc)
    queue, skipped = [], []
    for a in accounts:
        if len(queue) == count:
            break
        if a["account"] in done:
            continue
        try:
            bd = recent_posts(a["account"])
        except (SystemExit, urllib.error.HTTPError, KeyError) as e:
            # personal (non-creator) accounts can't be read through the API
            skipped.append({"account": a["account"], "why": f"not readable via API: {str(e)[:120]}"})
            continue
        posts = []
        for m in bd.get("media", {}).get("data", []):
            ts = datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
            posts.append({"permalink": m["permalink"], "date": ts.date().isoformat(),
                          "age_days": (now - ts).days, "type": m.get("media_product_type"),
                          "comments": m.get("comments_count"), "likes": m.get("like_count"),
                          "caption": (m.get("caption") or "")[:900]})
        posts.sort(key=lambda p: p["age_days"])
        if not posts or posts[0]["age_days"] > INACTIVE_DAYS:
            last = posts[0]["date"] if posts else "never"
            skipped.append({"account": a["account"], "why": f"inactive (last post {last})"})
            continue
        queue.append({**a, "followers_now": bd.get("followers_count"), "posts": posts[:3]})
        print(f"{a['n']:>3} {a['account']}: latest post {posts[0]['date']}")
    if not queue and skipped and all(s["why"].startswith("not readable") for s in skipped):
        raise SystemExit("business_discovery failed for every account: " + skipped[0]["why"])
    out = {"generated": now.isoformat(timespec="minutes"), "queue": queue, "skipped": skipped}
    (DIR / "queue.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for s in skipped:
        print("skipped", s["account"], "-", s["why"])


if __name__ == "__main__":
    main()
