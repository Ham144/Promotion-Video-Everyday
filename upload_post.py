"""Upload-Post social account connector for Rachel customer profiles.

The provider key stays server-side. Customer credentials are handled by the
provider's hosted OAuth flow, never by Rachel or the owner's n8n workflow.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

BASE_URL = "https://api.upload-post.com/api"
PLATFORMS = ("instagram", "facebook", "tiktok", "youtube", "linkedin")


class ProviderError(Exception):
    def __init__(self, status, code="provider_error"):
        self.status = status
        self.code = code
        super().__init__(f"Upload-Post request failed: {status} {code}")


class UploadPost:
    def __init__(self, api_key=None, base_url=BASE_URL):
        self.api_key = api_key or os.environ.get("UPLOAD_POST_API_KEY", "")
        self.base_url = base_url.rstrip("/")
        if not self.api_key:
            raise ValueError("UPLOAD_POST_API_KEY is missing")

    def _request(self, method, path, payload=None):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self.base_url + path,
            data=data,
            method=method,
            headers={
                "Authorization": "Apikey " + self.api_key,
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as res:
                return json.load(res)
        except urllib.error.HTTPError as exc:
            try:
                body = json.loads(exc.read(4096))
                code = body.get("error_code") or body.get("code") or "provider_error"
            except (ValueError, OSError):
                code = "provider_error"
            raise ProviderError(exc.code, code) from None

    def account_status(self):
        result = self._request("GET", "/uploadposts/users")
        return {
            "plan": result.get("plan"),
            "limit": result.get("limit"),
            "profile_count": len(result.get("profiles") or []),
        }

    def get_profile(self, username):
        safe_name = urllib.parse.quote(username, safe="")
        return self._request("GET", "/uploadposts/users/" + safe_name).get("profile")

    def create_profile(self, username, display_name):
        return self._request("POST", "/uploadposts/users", {
            "username": username,
            "display_name": display_name[:100],
        }).get("profile")

    def connect_link(self, username, redirect_url, logo_url):
        result = self._request("POST", "/uploadposts/users/generate-jwt", {
            "username": username,
            "redirect_url": redirect_url,
            "logo_image": logo_url,
            "connect_title": "Hubungkan akun sosial ke Rachel",
            "connect_description": "Pilih akun yang ingin dipakai untuk Auto-Post.",
            "redirect_button_text": "Kembali ke Rachel",
            "platforms": list(PLATFORMS),
        })
        url = result.get("access_url")
        if not url or not url.startswith("https://"):
            raise ProviderError(502, "missing_access_url")
        return url

    def _post_multipart(self, endpoint, files, data, key):
        import requests
        headers = {"Authorization": "Apikey " + self.api_key, "Accept": "application/json"}
        if key:
            headers["Idempotency-Key"] = key
        res = requests.post(self.base_url + endpoint, headers=headers, timeout=600, files=files, data=data)
        try:
            body = res.json()
        except ValueError:
            body = {}
        if res.status_code >= 400:
            raise ProviderError(res.status_code, body.get("error_code") or body.get("message") or "provider_error")
        return body

    @staticmethod
    def _form(user, caption, platforms, extra):
        data = [("user", user), ("title", caption)] + [("platform[]", p) for p in platforms]
        for k, v in (extra or {}).items():
            data.append((k, v))
        return data

    def upload_reel(self, user, path, caption, key=None, platforms=("instagram",), extra=None):
        """Post one video in ONE call to every platform listed (Instagram as a Reel shared to feed).
        extra = per-platform fields (x_title, youtube_title, facebook_page_id, description...). key -> Idempotency-Key."""
        ex = {"media_type": "REELS", "share_to_feed": "true"} if "instagram" in platforms else {}
        ex.update(extra or {})
        with open(path, "rb") as fh:
            return self._post_multipart("/upload", {"video": (os.path.basename(path), fh, "video/mp4")},
                                        self._form(user, caption, platforms, ex), key)

    def upload_carousel(self, user, paths, caption, key=None, platforms=("instagram",), extra=None):
        """Post 2-10 images as one carousel/photo post in ONE call to every platform listed. key -> Idempotency-Key."""
        handles = [open(p, "rb") for p in paths]
        try:
            files = [("photos[]", (os.path.basename(p), fh, "image/png" if p.lower().endswith(".png") else "image/jpeg"))
                     for p, fh in zip(paths, handles)]
            return self._post_multipart("/upload_photos", files, self._form(user, caption, platforms, extra), key)
        finally:
            for fh in handles:
                fh.close()

    def upload_status(self, request_id):
        return self._request("GET", "/uploadposts/status?request_id=" + urllib.parse.quote(request_id, safe=""))


def connected_platforms(profile):
    accounts = (profile or {}).get("social_accounts") or {}
    result = {}
    for platform in PLATFORMS:
        account = accounts.get(platform)
        result[platform] = isinstance(account, dict) and bool(account) and not account.get("reauth_required", False)
    return result
