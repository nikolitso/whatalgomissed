"""Post ranked articles (content/articles) to Instagram as a carousel and to Bluesky with a link card.

Usage (in the Action):
  python scripts/article_post.py due      post every article whose `post_at` has come; waits if one is due within 5.5 hours
  python scripts/article_post.py check    test everything without publishing (Instagram prepares the carousels, nothing goes out)
  python scripts/article_post.py show     print the texts (needs no secrets)

An article is posted when its front matter has post_at: "2026-12-29T17:00:00+00:00" and these files exist:
  assets/instagram/<slug>/*.jpg, content/social/<slug>-instagram.txt, content/social/<slug>-bluesky.txt
Posted articles are recorded in content/articles_posted.json, per network.
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bluesky_post as bsky  # noqa: E402
import instagram_post as ig  # noqa: E402
from share_on_x import BSKY_TAG, field  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "content" / "articles_posted.json"
SOCIAL = ROOT / "content" / "social"
SITE = "https://whatalgomissed.com/"
LONGEST_WAIT = timedelta(hours=5.5)  # a GitHub job may run for 6 hours
HANDLE = os.environ.get("BLUESKY_HANDLE", "whatalgomissed.bsky.social")


def now():
    return datetime.now(timezone.utc)


def load_state():
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}


def record(slug, network):
    state = load_state()
    state.setdefault(slug, {})[network] = now().isoformat(timespec="seconds")
    STATE.write_text(json.dumps(state, indent=1) + "\n", encoding="utf-8")


def articles():
    out = []
    for p in sorted((ROOT / "content" / "articles").glob("*.md")):
        fm = p.read_text(encoding="utf-8").replace("\r\n", "\n").split("\n---", 1)[0]
        if not field(fm, "post_at") or field(fm, "draft").lower() == "true":
            continue
        s = p.stem
        out.append({"slug": s, "at": datetime.fromisoformat(field(fm, "post_at")), "title": field(fm, "title"),
                    "desc": field(fm, "subtitle"), "cover": field(fm, "cover"), "url": f"{SITE}{s}/",
                    "caption": (SOCIAL / f"{s}-instagram.txt").read_text(encoding="utf-8").strip(),
                    "text": (SOCIAL / f"{s}-bluesky.txt").read_text(encoding="utf-8").strip(),
                    "slides": [f.name for f in sorted((ROOT / "assets" / "instagram" / s).glob("*.jpg"))]})
    for a in out:
        assert 2 <= len(a["slides"]) <= 10, f"{a['slug']}: a carousel needs 2-10 pictures"
        assert len(a["text"]) <= 300 and a["url"] in a["text"], f"{a['slug']}: Bluesky text too long or without the link"
        assert len(a["caption"]) <= 2200, f"{a['slug']}: caption too long"
    return sorted(out, key=lambda a: a["at"])


def container(user, params):
    """Create a container and wait until Instagram has processed it. Nothing is public at this point."""
    for attempt in range(4):
        try:
            cid = ig.call(f"{user}/media", params, post=True)["id"]
            break
        except SystemExit as e:  # e.g. error 9004, picture not reachable yet
            if attempt == 3:
                raise
            print(f"retrying: {e}")
            time.sleep(30)
    for _ in range(40):
        status = ig.call(cid, {"fields": "status_code"}).get("status_code")
        if status == "FINISHED":
            return cid
        if status in ("ERROR", "EXPIRED"):
            raise SystemExit(f"Instagram could not process a container ({status})")
        time.sleep(5)
    raise SystemExit("Instagram did not finish processing in time")


def instagram(a, publish):
    user = ig.USER_ID or ig.call("me", {"fields": "user_id"})["user_id"]
    recent = ig.call(f"{user}/media", {"fields": "caption", "limit": 25}).get("data", [])
    if any(f"whatalgomissed.com/{a['slug']}/" in (m.get("caption") or "") for m in recent):
        print(f"{a['slug']}: already on Instagram")
        return
    kids = [container(user, {"image_url": f"{SITE}assets/instagram/{a['slug']}/{n}", "is_carousel_item": "true"}) for n in a["slides"]]
    whole = container(user, {"media_type": "CAROUSEL", "children": ",".join(kids), "caption": a["caption"]})
    if not publish:
        print(f"{a['slug']}: Instagram accepted {len(kids)} slides and the caption (not published)")
        return
    ig.call(f"{user}/media_publish", {"creation_id": whole}, post=True)
    print(f"{a['slug']}: posted to Instagram")


def bluesky(a, publish):
    if a["slug"] in bsky.already_on_bluesky(HANDLE):
        print(f"{a['slug']}: already on Bluesky")
        return
    b = a["text"].encode()
    facets = []
    for text, feature in ((a["url"], {"$type": "app.bsky.richtext.facet#link", "uri": a["url"]}),
                          (BSKY_TAG, {"$type": "app.bsky.richtext.facet#tag", "tag": BSKY_TAG.lstrip("#")})):
        at = b.rfind(text.encode())
        if at >= 0:
            facets.append({"index": {"byteStart": at, "byteEnd": at + len(text.encode())}, "features": [feature]})
    img = (ROOT / "assets" / "backdrops" / f"{a['cover']}.jpg").read_bytes()
    assert len(img) < 950_000, "picture too big for a Bluesky card"
    session = bsky.api("com.atproto.server.createSession", {"identifier": HANDLE, "password": os.environ["BLUESKY_APP_PASSWORD"]})
    if not publish:
        print(f"{a['slug']}: Bluesky login works, {len(a['text'])} characters, {len(facets)} links (not published)")
        return
    token = session["accessJwt"]
    card = {"uri": a["url"], "title": f"{a['title']} | What Algo Missed", "description": a["desc"][:300],
            "thumb": bsky.api("com.atproto.repo.uploadBlob", raw=img, token=token, ctype="image/jpeg")["blob"]}
    bsky.api("com.atproto.repo.createRecord", {"repo": session["did"], "collection": "app.bsky.feed.post", "record": {
        "$type": "app.bsky.feed.post", "text": a["text"], "facets": facets, "langs": ["en"],
        "createdAt": now().isoformat().replace("+00:00", "Z"),
        "embed": {"$type": "app.bsky.embed.external", "external": card}}}, token=token)
    print(f"{a['slug']}: posted to Bluesky")


NETWORKS = {"instagram": instagram, "bluesky": bluesky}


def run(todo, publish):
    failed = False
    for a in todo:
        for name, send in NETWORKS.items():
            if publish and name in load_state().get(a["slug"], {}):
                continue
            try:  # a problem on one network must not stop the other
                send(a, publish)
                if publish:
                    record(a["slug"], name)
            except (Exception, SystemExit) as e:
                failed = True
                print(f"FAILED {a['slug']} on {name}: {e}")
    return failed


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "show"
    if mode == "show":
        for a in articles():
            print(f"=== {a['slug']} at {a['at']} · {len(a['slides'])} slides\n{a['caption']}\n--- Bluesky ({len(a['text'])})\n{a['text']}\n")
        return
    if mode == "check":
        sys.exit(run(articles(), publish=False))
    assert mode == "due", mode
    waiting = [a for a in articles() if set(NETWORKS) - set(load_state().get(a["slug"], {}))]
    if not waiting:
        print("everything is posted")
        return
    wait = waiting[0]["at"] - now()
    if wait > LONGEST_WAIT:
        print(f"next is {waiting[0]['slug']} at {waiting[0]['at']}; a later run will take it")
        return
    if wait > timedelta(0):
        print(f"waiting until {waiting[0]['at']} for {waiting[0]['slug']}", flush=True)
        time.sleep(wait.total_seconds())
        subprocess.run(["git", "pull", "--rebase", "-q"], cwd=ROOT, check=True)  # the wait can be hours long
    sys.exit(run([a for a in articles() if a["at"] <= now()], publish=True))


if __name__ == "__main__":
    main()
