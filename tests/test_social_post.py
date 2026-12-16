import io, json, os, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import social_post as sp


class Resp(io.BytesIO):
    def __init__(self, body, status=200):
        super().__init__(json.dumps(body).encode()); self.status = status
    def __enter__(self): return self
    def __exit__(self, *a): pass


class Fake:
    def __init__(self): self.calls = []
    def __call__(self, req, timeout=None):
        body = json.loads(req.data) if req.data else None
        self.calls.append((req.get_method(), req.full_url, body))
        if "zernio" in req.full_url:
            if req.full_url.endswith("/accounts"):
                return Resp({"accounts": [{"_id": "ig1", "platform": "instagram"}, {"_id": "yt1", "platform": "youtube"}]})
            return Resp({"post": {"_id": "p1", "status": "published"}})
        q = body["query"]
        if "organizations" in q: return Resp({"data": {"account": {"organizations": [{"id": "o1"}]}}})
        if "channels" in q:
            return Resp({"data": {"channels": [{"id": "li", "service": "linkedin"}, {"id": "fb", "service": "facebook"},
                                               {"id": "x", "service": "twitter"}]}})
        return Resp({"data": {"createPost": {"post": {"id": "b-" + body["variables"]["input"]["channelId"]}}}})


VID = "https://rachel.pethalvoid.com/m/v.mp4"
IMGS = ["https://rachel.pethalvoid.com/m/%d.png" % i for i in range(6)]


class T(unittest.TestCase):
    def setUp(self):
        os.environ.update(ZERNIO_API_KEY="zk", BUFFER_API_KEY="bk"); os.environ.pop("AUTOPOST_LIVE", None)

    def test_gate_blocks_without_network(self):
        f = Fake()
        with self.assertRaises(sp.SocialPostError): sp.cross_post("video", VID, "hi", opener=f)
        with self.assertRaises(sp.SocialPostError): sp.Zernio(opener=f).post("video", VID, "hi")
        with self.assertRaises(sp.SocialPostError): sp.Buffer(opener=f).post("video", VID, "hi")
        self.assertEqual(f.calls, [])

    def test_video_all_five(self):
        os.environ["AUTOPOST_LIVE"] = "1"; f = Fake()
        cap = "Rachel makes your ads in minutes. " * 20 + "https://rachel.pethalvoid.com"
        out = sp.cross_post("video", VID, cap, youtube_title="Rachel demo", opener=f)
        self.assertEqual(out["errors"], [])
        z = [c for c in f.calls if c[1].endswith("/posts")][0][2]
        self.assertEqual({p["platform"] for p in z["platforms"]}, {"instagram", "youtube"})
        self.assertEqual(z["mediaItems"], [{"url": VID, "type": "video"}])
        yt = [p for p in z["platforms"] if p["platform"] == "youtube"][0]
        self.assertEqual(yt["platformSpecificData"]["title"], "Rachel demo")
        posts = {c[2]["variables"]["input"]["channelId"]: c[2]["variables"]["input"] for c in f.calls
                 if c[2] and "createPost" in c[2].get("query", "")}
        self.assertEqual(set(posts), {"li", "fb", "x"})
        self.assertLessEqual(len(posts["x"]["text"]), 280)
        self.assertTrue(posts["x"]["text"].endswith("https://rachel.pethalvoid.com"))
        self.assertEqual(posts["li"]["text"], cap)
        self.assertEqual(posts["fb"]["assets"], [{"video": {"url": VID}}])
        self.assertEqual(posts["fb"]["metadata"], {"facebook": {"type": "reel"}})

    def test_carousel_skips_youtube_and_caps_x(self):
        os.environ["AUTOPOST_LIVE"] = "1"; f = Fake()
        sp.cross_post("carousel", IMGS, "Five ad ideas", opener=f)
        z = [c for c in f.calls if c[1].endswith("/posts")][0][2]
        self.assertEqual([p["platform"] for p in z["platforms"]], ["instagram"])
        self.assertEqual(len(z["mediaItems"]), 6)
        posts = {c[2]["variables"]["input"]["channelId"]: c[2]["variables"]["input"] for c in f.calls
                 if c[2] and "createPost" in c[2].get("query", "")}
        self.assertEqual(len(posts["x"]["assets"]), 4); self.assertEqual(len(posts["li"]["assets"]), 6)

    def test_validation(self):
        for k, u in (("video", [VID, VID]), ("carousel", [IMGS[0]]), ("video", "http://x/v.mp4"), ("gif", VID)):
            with self.assertRaises(sp.SocialPostError): sp.cross_post(k, u, "c")

    def test_missing_account_reported(self):
        os.environ["AUTOPOST_LIVE"] = "1"
        class NoYT(Fake):
            def __call__(s, req, timeout=None):
                if req.full_url.endswith("/accounts"):
                    return Resp({"accounts": [{"_id": "ig1", "platform": "instagram"}]})
                return Fake.__call__(s, req, timeout)
        out = sp.cross_post("video", VID, "c", opener=NoYT())
        self.assertTrue(any("youtube" in e for e in out["errors"])); self.assertEqual(len(out["buffer"]), 3)

    def test_fit_x(self):
        self.assertEqual(sp.fit_x("short"), "short")
        self.assertLessEqual(len(sp.fit_x("word " * 100)), 280)


if __name__ == "__main__":
    unittest.main()
