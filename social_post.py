"""Cross-post Rachel content via free-plan schedulers (no posting unless AUTOPOST_LIVE=1).

Zernio  -> Instagram + YouTube   (https://zernio.com/api/v1, POST /posts, mediaItems)
Buffer  -> LinkedIn, Facebook Page, X (GraphQL https://api.buffer.com, createPost + assets)

Media must be public, stable HTTPS URLs (both services fetch them at publish time).
Keys come from ZERNIO_API_KEY / BUFFER_API_KEY in shop.env and are never logged.
"""
import json
import os
import urllib.error
import urllib.request

ZERNIO_BASE = "https://zernio.com/api/v1"
BUFFER_URL = "https://api.buffer.com"
X_LIMIT = 280
ZERNIO_PLATFORMS = ("instagram", "youtube")
BUFFER_SERVICES = ("linkedin", "facebook", "twitter")


class SocialPostError(Exception):
    pass


def live():
    return os.environ.get("AUTOPOST_LIVE", "0").strip() == "1"


def _require_live():
    if not live():
        raise SocialPostError("AUTOPOST_LIVE is not 1: publishing disabled")


def _http(method, url, key, payload=None, opener=None, timeout=60):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": "Bearer " + key, "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=timeout) as r:
            body = r.read().decode() or "{}"
            return getattr(r, "status", 200), json.loads(body)
    except urllib.error.HTTPError as e:
        raise SocialPostError("%s %s -> HTTP %s" % (method, url.split("?")[0], e.code)) from None
    except urllib.error.URLError as e:
        raise SocialPostError("network error: %s" % e.reason) from None


def fit_x(caption, limit=X_LIMIT):
    """Trim a caption to X's limit on a word boundary, keeping a trailing URL if one fits."""
    caption = caption.strip()
    if len(caption) <= limit:
        return caption
    words = caption.split()
    url = words[-1] if words and words[-1].startswith("http") else ""
    room = limit - (len(url) + 1 if url else 0) - 1  # 1 for the ellipsis
    body = (" ".join(words[:-1]) if url else caption)[:room]
    if " " in body:
        body = body.rsplit(" ", 1)[0]
    out = body.rstrip(" ,.;:-") + "…" + ((" " + url) if url else "")
    return out[:limit]


def _media(kind, urls):
    if kind not in ("video", "carousel"):
        raise SocialPostError("kind must be video or carousel")
    urls = [urls] if isinstance(urls, str) else list(urls)
    if not urls or not all(u.startswith("https://") for u in urls):
        raise SocialPostError("media must be public https URLs")
    if kind == "video" and len(urls) != 1:
        raise SocialPostError("video post takes exactly one URL")
    if kind == "carousel" and not 2 <= len(urls) <= 10:
        raise SocialPostError("carousel needs 2-10 images")
    return urls


class Zernio:
    def __init__(self, key=None, opener=None):
        self.key = key or os.environ.get("ZERNIO_API_KEY", "")
        if not self.key:
            raise SocialPostError("ZERNIO_API_KEY is missing")
        self.opener = opener

    def accounts(self):
        _, d = _http("GET", ZERNIO_BASE + "/accounts", self.key, opener=self.opener)
        return {a["platform"]: a["_id"] for a in d.get("accounts", []) if a.get("isActive", True)}

    def post(self, kind, media_urls, caption, platforms=ZERNIO_PLATFORMS, youtube_title=None):
        urls = _media(kind, media_urls)
        platforms = [p for p in platforms if not (p == "youtube" and kind != "video")]  # YouTube = video only
        _require_live()
        ids = self.accounts()
        targets = []
        for p in platforms:
            if p not in ids:
                raise SocialPostError("Zernio has no connected %s account" % p)
            t = {"platform": p, "accountId": ids[p]}
            if p == "youtube":
                title = (youtube_title or caption.splitlines()[0])[:100]
                t["platformSpecificData"] = {"title": title, "visibility": "public"}
            targets.append(t)
        mtype = "video" if kind == "video" else "image"
        payload = {"content": caption, "publishNow": True, "platforms": targets,
                   "mediaItems": [{"url": u, "type": mtype} for u in urls]}
        status, d = _http("POST", ZERNIO_BASE + "/posts", self.key, payload, opener=self.opener)
        post = d.get("post", {})
        if status == 207 or post.get("status") in ("failed", "partial"):
            raise SocialPostError("Zernio post %s: %s" % (post.get("status", status), post.get("_id")))
        return {"provider": "zernio", "id": post.get("_id"), "status": post.get("status")}


CREATE_POST = """mutation CreatePost($input: CreatePostInput!) {
  createPost(input: $input) {
    ... on PostActionSuccess { post { id } }
    ... on MutationError { message }
  }
}"""


class Buffer:
    def __init__(self, key=None, opener=None):
        self.key = key or os.environ.get("BUFFER_API_KEY", "")
        if not self.key:
            raise SocialPostError("BUFFER_API_KEY is missing")
        self.opener = opener

    def _gql(self, query, variables=None):
        _, d = _http("POST", BUFFER_URL, self.key, {"query": query, "variables": variables or {}}, opener=self.opener)
        if d.get("errors"):
            raise SocialPostError("Buffer GraphQL error: %s" % d["errors"][0].get("message"))
        return d["data"]

    def channels(self):
        orgs = self._gql("query { account { organizations { id } } }")["account"]["organizations"]
        out = {}
        for o in orgs:
            q = 'query($o: OrganizationId!) { channels(input:{organizationId:$o}) { id service isDisconnected } }'
            for ch in self._gql(q, {"o": o["id"]})["channels"]:
                if not ch.get("isDisconnected"):
                    out[ch["service"]] = ch["id"]
        return out

    def post(self, kind, media_urls, caption, services=BUFFER_SERVICES):
        urls = _media(kind, media_urls)
        _require_live()
        ids = self.channels()
        assets = [{"video": {"url": urls[0]}}] if kind == "video" else [{"image": {"url": u}} for u in urls]
        results = []
        for s in services:
            if s not in ids:
                raise SocialPostError("Buffer has no connected %s channel" % s)
            text = fit_x(caption) if s == "twitter" else caption
            a = assets[:4] if (s == "twitter" and kind == "carousel") else assets  # X allows max 4 images
            inp = {"text": text, "channelId": ids[s], "schedulingType": "automatic", "mode": "shareNow", "assets": a}
            if s == "facebook":  # Buffer requires a Facebook post type
                inp["metadata"] = {"facebook": {"type": "reel" if kind == "video" else "post"}}
            r = self._gql(CREATE_POST, {"input": inp})["createPost"]
            if "message" in r and "post" not in r:
                raise SocialPostError("Buffer %s: %s" % (s, r["message"]))
            results.append({"provider": "buffer", "service": s, "id": r["post"]["id"]})
        return results


def cross_post(kind, media_urls, caption, youtube_title=None, opener=None):
    """Post to all 5 accounts. Raises before any network call unless AUTOPOST_LIVE=1."""
    _media(kind, media_urls)
    _require_live()
    out = {"zernio": None, "buffer": None, "errors": []}
    for name, fn in (("zernio", lambda: Zernio(opener=opener).post(kind, media_urls, caption, youtube_title=youtube_title)),
                     ("buffer", lambda: Buffer(opener=opener).post(kind, media_urls, caption))):
        try:
            out[name] = fn()
        except SocialPostError as e:
            out["errors"].append("%s: %s" % (name, e))
    return out
