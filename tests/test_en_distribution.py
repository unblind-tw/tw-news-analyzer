# -*- coding: utf-8 -*-
"""英文版發送（Bluesky、Buttondown 電子報、每週追蹤）的離線測試。
依據《英文版發送交接單20261210v2》第四節驗收。
用法：python tests/run_tests.py；或 python tests/test_en_distribution.py <程式資料夾> <資料資料夾>
不連網路：Bluesky、Buttondown 的請求和 en-outbox 分支都換成假的。"""
import contextlib
import copy
import io
import json
import os
import sys
from datetime import datetime

SRC, DATA = sys.argv[1], sys.argv[2]
for k in ("BLUESKY_AUTOPOST", "EN_NEWSLETTER", "BLUESKY_HANDLE", "BLUESKY_APP_PASSWORD",
          "BUTTONDOWN_API_KEY", "GITHUB_STEP_SUMMARY"):
    os.environ.pop(k, None)
sys.path.insert(0, SRC)
os.chdir(DATA)  # 程式讀目前資料夾的 news_history_en.json（測試快照）
import en_distribution as ed  # noqa: E402

results = []


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(("✅" if cond else "❌"), name, detail)


SNAP = json.load(open("news_history_en.json", encoding="utf-8"))
PASSWORD = "app-pass-abcd-efgh-ijkl"
JWT = "jwt.token.SECRETVALUE123"
KEY = "bd-key-SECRET-0987654321"


# ---------- 假的外部服務 ----------
class FakeOutbox:
    store = {}
    saves = []

    def __init__(self):
        pass

    def read(self, name, default):
        return copy.deepcopy(FakeOutbox.store.get(name, default))

    def save(self, files, message):
        for k, v in files.items():
            FakeOutbox.store[k] = copy.deepcopy(v)
        FakeOutbox.saves.append(message)
        return "c0ffee"


class Resp:
    def __init__(self, status, data):
        self.status_code = status
        self._data = data
        self.content = json.dumps(data).encode()
        self.text = json.dumps(data)

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


CALLS = []
PROFILE = {"value": {"$type": "app.bsky.actor.profile", "displayName": "Unblind News", "description": "bio"},
           "cid": "bafyprofile"}
SUBSCRIBERS = {"n": 3}


def fake_request(method, url, headers=None, timeout=None, **kw):
    CALLS.append({"method": method, "url": url, "headers": dict(headers or {}), **kw})
    if url.endswith("com.atproto.server.createSession"):
        return Resp(200, {"did": "did:plc:test123", "accessJwt": JWT,
                          "didDoc": {"service": [{"id": "#atproto_pds", "serviceEndpoint": "https://pds.example"}]}})
    if url.endswith("com.atproto.repo.getRecord"):
        return Resp(200, copy.deepcopy(PROFILE))
    if url.endswith("com.atproto.repo.putRecord"):
        PROFILE["value"] = kw["json"]["record"]
        return Resp(200, {"uri": "at://did:plc:test123/app.bsky.actor.profile/self", "cid": "bafynew"})
    if url.endswith("com.atproto.repo.createRecord"):
        return Resp(200, {"uri": "at://did:plc:test123/app.bsky.feed.post/3abcpost", "cid": "bafypost"})
    if url.endswith("/v1/subscribers"):
        return Resp(200, {"count": SUBSCRIBERS["n"], "results": []})
    if url.endswith("/v1/emails") and method == "POST":
        return Resp(201, {"id": "em_test1", "status": kw["json"]["status"]})
    if "/v1/emails/" in url and method == "PATCH":
        return Resp(200, {"id": url.rsplit("/", 1)[-1]})
    return Resp(404, {"error": "NotFound"})


def fake_get(url, params=None, timeout=None):
    CALLS.append({"method": "GET", "url": url, "params": params})
    return Resp(200, {"followersCount": 12, "postsCount": 5})


ed.Outbox = FakeOutbox
ed.requests.request = fake_request
ed.requests.get = fake_get
ed.outbox_url = lambda name: f"https://example.invalid/{name}"


def at(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=ed.TW_TZ)


def run(cmd, env, now, history=None, args=()):
    """跑一次 run_*，回傳印出的文字。"""
    CALLS.clear()
    old = dict(os.environ)
    os.environ.update(env)
    ed.now_tw = lambda: now
    if history is not None:
        json.dump(history, open("news_history_en.json", "w", encoding="utf-8"), ensure_ascii=False)
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            {"bluesky": ed.run_bluesky, "newsletter": ed.run_newsletter, "weekly": ed.run_weekly}[cmd](list(args))
    finally:
        os.environ.clear()
        os.environ.update(old)
        json.dump(SNAP, open("news_history_en.json", "w", encoding="utf-8"), ensure_ascii=False)
    return buf.getvalue()


def reset():
    FakeOutbox.store, FakeOutbox.saves = {}, []
    PROFILE["value"] = {"$type": "app.bsky.actor.profile", "displayName": "Unblind News", "description": "bio"}


BSKY_ENV = {"BLUESKY_HANDLE": "someone.example", "BLUESKY_APP_PASSWORD": PASSWORD}

# ---------- 1. 哪些期別能發 ----------
usable_ids = [e["id"] for e in SNAP if ed.usable(e)]
check("快照：有 review 的 6 期能發", usable_ids[:6] == ["20261209_1845", "20261209_1145", "20261209_0745",
                                                      "20261208_1845", "20261208_1146", "20261208_0745"], str(usable_ids))
check("v5 以前（沒有 review）的期別一律不發", not any(ed.usable(e) for e in SNAP if "review" not in e))
flagged = copy.deepcopy(SNAP[0])
flagged["review"] = {"status": "flagged", "issues": ["x"]}
check("review.status＝flagged 不發", ed.unusable_reason(flagged) == "AI 對照檢查標成 flagged")
check("review 是空物件也算 v5（和 en.html 一樣）", ed.usable(dict(SNAP[0], review={})))

# ---------- 2. 貼文內容和 300 字元上限 ----------
long_e = copy.deepcopy(SNAP[0])
long_e["headline"] = "Very Long Headline " * 14
long_e["framing"] = [{"camp": c, "summary": "Emphasised " + "a very detailed framing point " * 20} for c in ("blue", "green")]
huge_e = copy.deepcopy(SNAP[0])
huge_e["headline"] = "標題" * 200
cases = [e for e in SNAP if ed.usable(e)] + [long_e, huge_e]
ok_len, ok_facet, ok_ai, ok_card = True, True, True, True
for e in cases:
    p = ed.build_post(e)
    t = p["text"]
    ok_len &= len(t) <= 300 and len(t.encode("utf-8")) <= 3000
    f = p["facets"][0]["index"]
    ok_facet &= t.encode("utf-8")[f["byteStart"]:f["byteEnd"]].decode("utf-8") == "unblindnews.com/en-method"
    ok_ai &= "AI-generated" in t
    ok_card &= p["embed"]["external"]["uri"] == f"https://unblindnews.com/en#{e['id']}"
check("每則貼文都不超過 300 字元、3000 bytes（含超長標題、超長框架）", ok_len)
check("方法說明連結的 facet 位置正確（UTF-8 位元組）", ok_facet)
check("每則都標明 AI-generated", ok_ai)
check("連結卡連到 /en#期別", ok_card)
p0 = ed.build_post(SNAP[0])
check("貼文有標題和藍綠兩邊的框架", p0["text"].startswith(SNAP[0]["headline"])
      and "Blue-leaning outlets" in p0["text"] and "green-leaning outlets" in p0["text"], p0["text"])
check("語言標成英文、用連結卡（external embed）",
      p0["langs"] == ["en"] and p0["embed"]["$type"] == "app.bsky.embed.external")

# ---------- 3. Bluesky 三種開關 ----------
NOW = at("2026-12-09 19:20")  # 快照最新一期 12/9 18:45
reset()
out = run("bluesky", dict(BSKY_ENV, BLUESKY_AUTOPOST="off"), NOW)
check("off：不連網、不寫紀錄", not CALLS and not FakeOutbox.saves, out.strip())

reset()
out = run("bluesky", dict(BSKY_ENV, BLUESKY_AUTOPOST="preview"), NOW)
paths = [c["url"].rsplit("/", 1)[-1] for c in CALLS]
rec = FakeOutbox.store.get(ed.POSTED_FILE, {}).get("posted", [{}])[0]
check("preview：不呼叫發文 API（createRecord）", "com.atproto.repo.createRecord" not in paths, str(paths))
check("preview：紀錄一筆草稿（期別、時間、網址、全文）",
      rec.get("status") == "draft" and rec.get("id") == "20261209_1845" and rec.get("link", "").endswith("#20261209_1845")
      and rec.get("text") and rec.get("at") == "2026-12-09 19:20", json.dumps(rec, ensure_ascii=False)[:200])
check("preview：個人檔案加上 bot 自我標籤，名稱和簡介保留",
      PROFILE["value"].get("labels", {}).get("values") == [{"val": "bot"}]
      and PROFILE["value"].get("displayName") == "Unblind News" and PROFILE["value"].get("description") == "bio")
put = next(c for c in CALLS if c["url"].endswith("putRecord"))
check("改個人檔案時帶 swapRecord（避免蓋掉別人同時的修改）", put["json"].get("swapRecord") == "bafyprofile")
saved = json.dumps(FakeOutbox.store, ensure_ascii=False)
check("紀錄和輸出不含密碼、權杖", PASSWORD not in saved + out and JWT not in saved + out)

n_put = sum(c["url"].endswith("putRecord") for c in CALLS)
out = run("bluesky", dict(BSKY_ENV, BLUESKY_AUTOPOST="preview"), NOW)
check("preview 再跑一次：同一期不重複產生草稿，標籤已有就不再改",
      len(FakeOutbox.store[ed.POSTED_FILE]["posted"]) == 1 and not any(c["url"].endswith("putRecord") for c in CALLS), out.strip()[:120])

out = run("bluesky", dict(BSKY_ENV, BLUESKY_AUTOPOST="on"), NOW)
rec = FakeOutbox.store[ed.POSTED_FILE]["posted"][0]
creates = [c for c in CALLS if c["url"].endswith("createRecord")]
check("on：預覽過的期別照樣發一次", len(creates) == 1 and rec.get("status") == "posted"
      and rec.get("post_url") == "https://bsky.app/profile/did:plc:test123/post/3abcpost")
check("on：發文送到帳號自己的 PDS，帶 createdAt", creates and creates[0]["url"].startswith("https://pds.example/")
      and creates[0]["json"]["record"].get("createdAt", "").endswith("Z"))
check("on：發文內容沒有自動追蹤、按讚、轉發", not any(x in c["url"] for c in CALLS
                                         for x in ("graph.follow", "feed.like", "feed.repost")))
out = run("bluesky", dict(BSKY_ENV, BLUESKY_AUTOPOST="on"), NOW)
check("on 再跑一次：不重複發文", not any(c["url"].endswith("createRecord") for c in CALLS), out.strip()[:80])

reset()
hist = [flagged] + SNAP[1:]
run("bluesky", dict(BSKY_ENV, BLUESKY_AUTOPOST="on"), NOW, history=hist)
check("最新一期 flagged：不發，也不拿上一期來補", not CALLS and not FakeOutbox.saves)
reset()
run("bluesky", dict(BSKY_ENV, BLUESKY_AUTOPOST="on"), at("2026-12-10 07:50"))
check("最新一期超過 8 小時：不補發", not CALLS and not FakeOutbox.saves)
reset()
rerun = dict(copy.deepcopy(SNAP[0]), id="20261209_1846", generated_at="2026-12-09 18:46")
FakeOutbox.store[ed.POSTED_FILE] = {"posted": [{"id": "20261209_1845", "date": "2026-12-09", "period": "晚報", "status": "posted"}]}
run("bluesky", dict(BSKY_ENV, BLUESKY_AUTOPOST="on"), NOW, history=[rerun] + SNAP)
check("同一時段重跑的報告（新期別編號）不再發", not any(c["url"].endswith("createRecord") for c in CALLS))
reset()
try:
    run("bluesky", {"BLUESKY_AUTOPOST": "on"}, NOW)
    check("on 但沒有 Secrets：停下並報錯", False)
except RuntimeError as ex:
    check("on 但沒有 Secrets：停下並報錯", "Secrets" in str(ex))

# ---------- 4. 電子報 ----------
NL_ENV = {"EN_NEWSLETTER": "preview", "BUTTONDOWN_API_KEY": KEY}
reset()
run("newsletter", NL_ENV, at("2026-12-09 17:30"))
check("18:00 以前不組信", not CALLS and not FakeOutbox.saves)

reset()
run("newsletter", NL_ENV, at("2026-12-07 19:10"))
check("當天沒有能顯示的期別（12/7 都是 v5 以前）：不建草稿、不呼叫 API", not CALLS and not FakeOutbox.saves)

reset()
out = run("newsletter", NL_ENV, at("2026-12-09 19:10"))
post = next((c for c in CALLS if c["url"].endswith("/v1/emails")), {})
body = (post.get("json") or {}).get("body", "")
rec = (FakeOutbox.store.get(ed.NEWSLETTER_FILE) or {}).get("emails", [{}])[0]
check("preview：建立草稿（status＝draft），不加寄送確認標頭",
      post.get("json", {}).get("status") == "draft" and "X-Buttondown-Live-Dangerously" not in post.get("headers", {}))
check("信件合併當天三期（早→晚），每期都連到 /en#期別",
      rec.get("editions") == ["20261209_0745", "20261209_1145", "20261209_1845"]
      and all(f"unblindnews.com/en#{i}" in body for i in rec["editions"]), str(rec.get("editions")))
check("信件有 AI 揭露、方法說明連結，用 Markdown 模式",
      "AI assistance" in body and "https://unblindnews.com/en-method" in body
      and body.startswith("<!-- buttondown-editor-mode: plaintext -->"))
check("主旨以最新一期標題開頭、標出另外幾期", post.get("json", {}).get("subject", "").startswith("Dec 9: ")
      and "(+2 more)" in post["json"]["subject"], post.get("json", {}).get("subject"))
check("信件沒有自己加退訂連結（交給 Buttondown 自動加）", "unsubscribe" not in body.lower())
check("記錄訂閱數", FakeOutbox.store[ed.NEWSLETTER_FILE]["subscribers"][0]["count"] == 3)
saved = json.dumps(FakeOutbox.store, ensure_ascii=False)
check("電子報紀錄和輸出不含金鑰", KEY not in saved + out)

out = run("newsletter", NL_ENV, at("2026-12-09 20:00"))
check("同一天、同樣幾期：不再建第二份草稿", not any(c["url"].endswith("/v1/emails") for c in CALLS), out.strip()[:80])

FakeOutbox.store[ed.NEWSLETTER_FILE]["emails"][0]["editions"] = ["20261209_0745", "20261209_1145"]
run("newsletter", NL_ENV, at("2026-12-09 19:30"))
patch = [c for c in CALLS if c["method"] == "PATCH"]
check("多了一期（例如晚報後來才好）：更新同一份草稿，不另建", len(patch) == 1 and patch[0]["url"].endswith("/em_test1")
      and "status" not in patch[0]["json"])

reset()
out = run("newsletter", NL_ENV, at("2026-12-10 10:00"), args=["--date", "2026-12-09"])
check("手動指定日期（--date）時不受 18:00 限制", any(c["url"].endswith("/v1/emails") for c in CALLS))

reset()
run("newsletter", {"EN_NEWSLETTER": "on", "BUTTONDOWN_API_KEY": KEY}, at("2026-12-09 19:10"))
post = next(c for c in CALLS if c["url"].endswith("/v1/emails"))
check("on：寄出（about_to_send）並帶第一次寄送的確認標頭",
      post["json"]["status"] == "about_to_send" and post["headers"].get("X-Buttondown-Live-Dangerously") == "true"
      and FakeOutbox.store[ed.NEWSLETTER_FILE]["emails"][0]["status"] == "sent")
run("newsletter", {"EN_NEWSLETTER": "on", "BUTTONDOWN_API_KEY": KEY}, at("2026-12-09 21:00"))
check("on：同一天寄過就不再寄", not any(c["url"].endswith("/v1/emails") for c in CALLS))

reset()
SUBSCRIBERS["n"] = 80
out = run("newsletter", NL_ENV, at("2026-12-09 19:10"))
check("訂閱數到 80：紀錄標記 alert_80，並在摘要提醒", FakeOutbox.store[ed.NEWSLETTER_FILE]["subscribers"][0]["alert_80"]
      and "80 人" in out)
SUBSCRIBERS["n"] = 3

reset()
run("newsletter", {"EN_NEWSLETTER": "off", "BUTTONDOWN_API_KEY": KEY}, at("2026-12-09 19:10"))
check("電子報 off：不動", not CALLS and not FakeOutbox.saves)

# ---------- 5. 每週追蹤 ----------
reset()
out = run("weekly", {"BUTTONDOWN_API_KEY": KEY, "BLUESKY_HANDLE": "someone.example"}, at("2026-12-14 10:17"))
w = FakeOutbox.store.get(ed.WEEKLY_FILE, {}).get("weeks", [{}])[0]
check("每週：記訂閱數和 Bluesky 追蹤者（公開 getProfile，不用登入）",
      w.get("subscribers") == 3 and w.get("bluesky_followers") == 12 and w.get("week_of") == "2026-12-14"
      and any("app.bsky.actor.getProfile" in c["url"] for c in CALLS)
      and not any("createSession" in c["url"] for c in CALLS), json.dumps(w))
check("每週紀錄不含金鑰", KEY not in json.dumps(FakeOutbox.store) + out)

print(f"\n=== {sum(results)}/{len(results)} 通過")
sys.exit(0 if all(results) else 1)
