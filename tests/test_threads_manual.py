# -*- coding: utf-8 -*-
"""Threads 手動貼文（幕後文改用官方 API，《程式維護交接單20261213v1》第二、四節）。
用法：python tests/run_tests.py；或 python tests/test_threads_manual.py <程式資料夾> <資料資料夾>
不連 Threads：用假的 API 記下每次呼叫。"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

SRC, DATA = sys.argv[1], sys.argv[2]
for k in ("THREADS_AUTOPOST", "THREADS_ACCESS_TOKEN", "GITHUB_STEP_SUMMARY"):
    os.environ.pop(k, None)
sys.path.insert(0, SRC)
import threads_manual as tm  # noqa: E402

results = []


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(("✅" if cond else "❌"), name, detail)


TOKEN = "fake-token-123456"
NOW = datetime(2026, 12, 19, 10, 20, tzinfo=timezone(timedelta(hours=8)))


class FakeAPI:
    def __init__(self, fail_on=None, used=3, username="unblindnews", insights_error=False, text_override=None):
        self.calls, self.fail_on, self.used, self.username = [], fail_on, used, username
        self.insights_error, self.text_override = insights_error, text_override
        self.texts, self.n = {}, 0

    def __call__(self, method, path, token, **params):
        self.calls.append((method, path, dict(params)))
        if self.fail_on and self.fail_on(method, path, params):
            raise RuntimeError("Threads API 失敗：HTTP 500｜假的錯誤")
        if path == "me":
            return {"id": "U1", "username": self.username}
        if path.endswith("threads_publishing_limit"):
            return {"data": [{"quota_usage": self.used, "config": {"quota_total": 250}}]}
        if path.endswith("/insights"):
            if self.insights_error:
                raise RuntimeError("Threads API GET insights 失敗：HTTP 403｜permission｜code 10")
            return {"data": [{"name": "views", "values": [{"value": 120}]}, {"name": "likes", "values": [{"value": 2}]}]}
        if path.endswith("/threads"):
            self.n += 1
            self.texts[f"C{self.n}"] = params.get("text")
            return {"id": f"C{self.n}"}
        if path.endswith("/threads_publish"):
            mid = "M" + params["creation_id"][1:]
            self.texts[mid] = self.texts[params["creation_id"]]
            return {"id": mid}
        if method == "GET":
            return {"permalink": f"https://www.threads.com/@unblindnews/post/{path}",
                    "text": self.text_override if self.text_override is not None else self.texts.get(path)}
        raise AssertionError(path)

    def posts(self):
        return [c for c in self.calls if c[0] == "POST"]


def nowait(cid, token):
    pass


MAIN = "我用一台迷你電腦跑一個新聞比對系統。\n這週產出 21 期報告。\n你覺得還能加什麼？\n（AI 協助整理）"
REPLY = "LINE：https://lin.ee/PTTOEMY\n官網：https://unblindnews.com/t"

print("=== 一、主文＋第 2 則、話題標籤 ===")
api, saved = FakeAPI(), []
rec, lines = tm.run({"text": MAIN, "reply": REPLY, "topic_tag": "#SideProject", "dry_run": False, "request_id": "S04-20261219"},
                    api, nowait, [], TOKEN, now=NOW, checkpoint=lambda r: saved.append(r))
posts = api.posts()
check("狀態 posted", rec["status"] == "posted", rec["status"])
check("主文：TEXT、帶話題標籤（去掉 #）", posts[0][2].get("media_type") == "TEXT" and posts[0][2].get("topic_tag") == "SideProject"
      and posts[0][2].get("text") == MAIN, str(posts[0][2]))
check("第 2 則掛在主文底下（reply_to_id＝主文 ID）、不帶話題標籤",
      posts[2][2].get("reply_to_id") == rec["main"]["id"] and "topic_tag" not in posts[2][2], str(posts[2][2]))
check("POST 只有 4 次（主文建立＋發佈、第 2 則建立＋發佈）", len(posts) == 4, str(len(posts)))
check("兩則都有連結、讀回全文一致", rec["main"]["permalink"] and rec["reply"]["permalink"]
      and rec["main"]["text_match"] and rec["reply"]["text_match"])
check("主文發成功先存一次紀錄（checkpoint）", len(saved) == 1 and saved[0]["status"] == "main_posted")
check("紀錄有 request_id、類型、時間、話題標籤", rec["request_id"] == "S04-20261219" and rec["kind"] == "幕後文"
      and rec["at"] == "2026-12-19 10:20" and rec["topic_tag"] == "SideProject")
check("紀錄和 Summary 不含權杖", TOKEN not in json.dumps(rec, ensure_ascii=False) and TOKEN not in "\n".join(lines))

api = FakeAPI()
rec, _ = tm.run({"text": MAIN, "reply": "", "topic_tag": "", "dry_run": False}, api, nowait, [], TOKEN, now=NOW)
check("沒有第 2 則、沒有標籤：只發主文", rec["status"] == "posted" and len(api.posts()) == 2
      and "topic_tag" not in api.posts()[0][2])

print("\n=== 二、超過 500 字擋下 ===")
api = FakeAPI()
long = "字" * 501
rec, _ = tm.run({"text": long, "reply": REPLY, "dry_run": False}, api, nowait, [], TOKEN, now=NOW)
check("主文 501 字 → rejected，沒有呼叫 API", rec["status"] == "rejected" and not api.calls, rec["errors"])
rec, _ = tm.run({"text": MAIN, "reply": "字" * 495 + "🙂", "dry_run": False}, api, nowait, [], TOKEN, now=NOW)
check("第 2 則 495 字＋1 個 emoji（4 位元組）＝499 → 可以", rec["status"] == "posted", rec["errors"])
api = FakeAPI()
rec, _ = tm.run({"text": "字" * 497 + "🙂", "dry_run": False}, api, nowait, [], TOKEN, now=NOW)
check("497 字＋1 個 emoji＝501 → 擋下（emoji 以位元組計）", rec["status"] == "rejected" and not api.calls)
check("剛好 500 字 → 通過檢查", not tm.validate("字" * 500, "", "")[0])
for bad in ("a.b", "A&B", "兩 個字", "字" * 51):
    check(f"話題標籤「{bad[:10]}」→ 擋下", tm.validate(MAIN, "", bad)[0])
check("空主文 → 擋下", tm.validate("  ", REPLY, "")[0])

print("\n=== 三、失敗不重試 ===")
api = FakeAPI(fail_on=lambda m, p, q: p.endswith("/threads") and "reply_to_id" not in q)
rec, _ = tm.run({"text": MAIN, "reply": REPLY, "dry_run": False}, api, nowait, [], TOKEN, now=NOW)
check("主文建立失敗 → failed，只試 1 次，沒有發第 2 則", rec["status"] == "failed" and len(api.posts()) == 1, rec["errors"])
api = FakeAPI(fail_on=lambda m, p, q: p.endswith("/threads_publish"))
rec, _ = tm.run({"text": MAIN, "reply": REPLY, "dry_run": False}, api, nowait, [], TOKEN, now=NOW)
check("主文發佈失敗 → failed，發佈只試 1 次", rec["status"] == "failed"
      and sum(1 for c in api.posts() if c[1].endswith("threads_publish")) == 1)
api, saved = FakeAPI(fail_on=lambda m, p, q: "reply_to_id" in q), []
rec, _ = tm.run({"text": MAIN, "reply": REPLY, "dry_run": False}, api, nowait, [], TOKEN, now=NOW,
                checkpoint=lambda r: saved.append(r))
check("第 2 則失敗 → reply_failed，主文紀錄已先存，第 2 則只試 1 次",
      rec["status"] == "reply_failed" and rec["main"].get("id") and saved
      and sum(1 for c in api.posts() if "reply_to_id" in c[2]) == 1)


def boom(cid, token):
    raise RuntimeError("Threads 處理內容逾時")


api = FakeAPI()
rec, _ = tm.run({"text": MAIN, "reply": REPLY, "dry_run": False}, api, boom, [], TOKEN, now=NOW)
check("容器處理逾時 → failed，不重試", rec["status"] == "failed" and len(api.posts()) == 1)
api = FakeAPI(username="someone_else")
rec, _ = tm.run({"text": MAIN, "reply": REPLY, "dry_run": False}, api, nowait, [], TOKEN, now=NOW)
check("權杖帳號不是 @unblindnews → failed，不發文", rec["status"] == "failed" and not api.posts())
api = FakeAPI(used=249)
rec, _ = tm.run({"text": MAIN, "reply": REPLY, "dry_run": False}, api, nowait, [], TOKEN, now=NOW)
check("24 小時額度只剩 1 則、要發 2 則 → failed，不發文", rec["status"] == "failed" and not api.posts())
rec, _ = tm.run({"text": MAIN, "reply": REPLY, "dry_run": False}, FakeAPI(), nowait, [], "", now=NOW)
check("沒有權杖 → failed", rec["status"] == "failed")

print("\n=== 四、重複發、讀回不一致 ===")
posted, _ = tm.run({"text": MAIN, "reply": REPLY, "dry_run": False}, FakeAPI(), nowait, [], TOKEN, now=NOW)
api = FakeAPI()
rec, _ = tm.run({"text": MAIN + "\n", "reply": REPLY, "dry_run": False}, api, nowait, [posted], TOKEN, now=NOW)
check("同一段主文已經發過 → rejected，沒有呼叫 API", rec["status"] == "rejected" and not api.calls, rec["errors"])
dry, _ = tm.run({"text": MAIN, "reply": REPLY, "dry_run": True}, FakeAPI(), nowait, [], TOKEN, now=NOW)
rec, _ = tm.run({"text": MAIN, "reply": REPLY, "dry_run": False}, FakeAPI(), nowait, [dry], TOKEN, now=NOW)
check("只 dry-run 過的主文 → 可以正式發", rec["status"] == "posted")
rec, _ = tm.run({"text": MAIN, "reply": REPLY, "dry_run": False}, FakeAPI(text_override="被改過的字"), nowait, [], TOKEN, now=NOW)
check("讀回全文不一致 → posted_text_mismatch（不刪文，請人工看）", rec["status"] == "posted_text_mismatch")

print("\n=== 五、dry-run 不發文 ===")
api = FakeAPI()
rec, lines = tm.run({"text": MAIN, "reply": REPLY, "topic_tag": "AI", "dry_run": True}, api, nowait, [], TOKEN,
                    sample_media_id="M999", now=NOW)
check("dry-run：狀態 dry_run_ok、沒有任何 POST", rec["status"] == "dry_run_ok" and not api.posts(), rec["status"])
check("dry-run：有查帳號和額度", any(c[1] == "me" for c in api.calls) and any("publishing_limit" in c[1] for c in api.calls))
check("dry-run：試讀洞察，讀得到就寫數字", rec.get("insights", "").startswith("可以讀") and "views=120" in rec["insights"], rec.get("insights"))
rec, _ = tm.run({"text": MAIN, "reply": REPLY, "dry_run": True}, FakeAPI(insights_error=True), nowait, [], TOKEN,
                sample_media_id="M999", now=NOW)
check("dry-run：沒有洞察權限 → 寫「讀不到」，dry-run 照樣通過", rec["status"] == "dry_run_ok" and rec["insights"].startswith("讀不到"))
api = FakeAPI()
rec, _ = tm.run({"text": MAIN, "dry_run": True}, api, nowait, [], "", now=NOW)
check("dry-run 沒有權杖：只檢查字數，不呼叫 API", rec["status"] == "dry_run_ok" and not api.calls)
check("沒填 dry_run → 當成 dry-run", tm.run({"text": MAIN}, FakeAPI(), nowait, [], TOKEN, now=NOW)[0]["dry_run"] is True)

print("\n=== 六、流程設定 ===")
wf = open(os.path.join(SRC, ".github", "workflows", "threads_manual.yml"), encoding="utf-8").read()
check("流程只能手動執行", "workflow_dispatch:" in wf and "schedule:" not in wf and "push:" not in wf)
check("dry_run 預設 true", "default: true" in wf.split("dry_run:")[1].split("request_id:")[0])
check("輸入經環境變數傳入，不直接放進指令", "MANUAL_TEXT: ${{ inputs.text }}" in wf
      and "${{ inputs.text }}" not in wf.split("run: |")[-1])
check("紀錄分支和晚報分開", tm.BRANCH != "threads-cards" and tm.RECORD_FILE != "posted.json")

print("\n=== 七、每週成效（洞察） ===")


class InsightAPI:
    def __init__(self, replies_error=False):
        self.calls = []
        self.replies_error = replies_error

    def __call__(self, method, path, token, **params):
        self.calls.append((method, path, dict(params)))
        assert method == "GET", "洞察只可以讀"
        if path.endswith("/replies"):
            if self.replies_error:
                raise RuntimeError("Threads API GET replies 失敗：HTTP 403｜permission｜code 10")
            return {"data": [{"id": "M9", "permalink": "c9", "timestamp": "2026-12-12T10:00:00+0000", "text": "留言內容"},
                             {"id": "M8", "permalink": "c8", "timestamp": "2026-12-12T11:00:00+0000", "root_post": {"id": "APP_POST"}},
                             {"id": "BAD", "permalink": "cb", "timestamp": "2026-12-12T12:00:00+0000"}]}
        if path == "BAD/insights":
            raise RuntimeError("Threads API GET insights 失敗：HTTP 400｜media not found｜code 100")
        if path.endswith("/threads_insights"):
            return {"data": [{"name": "views", "period": "day", "values": [{"value": 100}, {"value": 50}, {"value": 7}]},
                             {"name": "followers_count", "period": "day", "total_value": {"value": 3}},
                             {"name": "likes", "period": "day", "total_value": {"value": 4}}]}
        if path.endswith("/insights"):
            n = int(path.split("/")[0][1:] or 0)
            return {"data": [{"name": "views", "period": "lifetime", "values": [{"value": 10 * n}]},
                             {"name": "likes", "period": "lifetime", "values": [{"value": n}]},
                             {"name": "replies", "period": "lifetime", "values": [{"value": 0}]}]}
        raise AssertionError(path)


evening = [{"id": "20261212_1845", "media_id": "M5", "posted_at": "2026-12-12 19:20", "permalink": "p5", "topic_tag": "政治", "tag_group": "broad"},
           {"id": "20261211_1845", "media_id": "BAD", "posted_at": "2026-12-11 18:59", "permalink": "pb", "topic_tag": "國民黨", "tag_group": "topic"},
           {"id": "20261210_1845", "media_id": "", "posted_at": "x"}]
manual = [{"request_id": "S04-20261219", "kind": "幕後文", "at": "2026-12-19 10:20", "dry_run": False, "main": {"id": "M7", "permalink": "p7"}, "topic_tag": "SideProject"},
          {"request_id": "test", "kind": "測試", "at": "2026-12-13 09:07", "dry_run": True, "main": {}}]
iapi = InsightAPI()
snap = tm.collect_insights(iapi, TOKEN, "U1", evening, manual, now=NOW)
by = {p["id"]: p for p in snap["posts"]}
check("晚報和幕後文都讀；dry-run 和沒有 media_id 的不讀", set(by) == {"20261212_1845", "20261211_1845", "S04-20261219"}, str(list(by)))
check("單篇數字：瀏覽、讚、回覆", by["20261212_1845"]["views"] == 50 and by["20261212_1845"]["likes"] == 5
      and by["S04-20261219"]["views"] == 70, json.dumps(by["20261212_1845"], ensure_ascii=False))
check("單篇讀不到：記錯誤、繼續讀下一篇", "error" in by["20261211_1845"] and snap["errors"] == 1 and "views" in by["S04-20261219"])
check("類型分開記（晚報／幕後文）、晚報保留標籤組別", by["20261212_1845"]["kind"] == "晚報" and by["S04-20261219"]["kind"] == "幕後文"
      and by["20261212_1845"]["tag_group"] == "broad")
check("帳號：時間序列加總（過去 7 天瀏覽 157）、粉絲數取總數", snap["account_7d"]["views"] == 157 and snap["account_7d"]["followers_count"] == 3,
      json.dumps(snap["account_7d"]))
cm = {c["media_id"]: c for c in snap["comments"]}
check("留言：列出別人貼文底下的，自己貼文底下的第 2 則不算", set(cm) == {"M9", "BAD"}, str(list(cm)))
check("留言：有瀏覽數和網址；單則讀不到就記錯誤", cm["M9"]["views"] == 90 and cm["M9"]["permalink"] == "c9" and "error" in cm["BAD"])
check("留言：不存留言內容", "留言內容" not in json.dumps(snap, ensure_ascii=False))
rep = [c for c in iapi.calls if c[1].endswith("/replies")][0][2]
check("留言：只讀最近 14 天", rep["since"] == int(NOW.timestamp()) - 14 * 24 * 3600)
bad = tm.collect_insights(InsightAPI(replies_error=True), TOKEN, "U1", evening, manual, now=NOW)
check("留言讀不到：記下原因，貼文和帳號數字照常", bad["comments"] == [] and "403" in bad["comments_error"]
      and bad["account_7d"]["views"] == 157 and len(bad["posts"]) == 3)
old_get = tm.tp.requests.get
def refused(url, params=None, timeout=None):
    raise tm.tp.requests.ConnectionError(f"Max retries exceeded with url: {url}?access_token={params['access_token']}")
tm.tp.requests.get = refused
try:
    tm.tp.api("GET", "U1/replies", TOKEN)
    msg = ""
except RuntimeError as e:
    msg = str(e)
finally:
    tm.tp.requests.get = old_get
check("連線失敗的訊息不含權杖和網址", "連線失敗：ConnectionError" in msg and TOKEN not in msg and "access_token" not in msg, msg)
acct = [c for c in iapi.calls if c[1].endswith("threads_insights")][0][2]
check("帳號洞察查過去 7 天（since／until）", acct["until"] - acct["since"] == 7 * 24 * 3600)
check("全部都是 GET（唯讀）", all(c[0] == "GET" for c in iapi.calls))
check("快照不含權杖", TOKEN not in json.dumps(snap, ensure_ascii=False))
wf2 = open(os.path.join(SRC, ".github", "workflows", "threads_insights.yml"), encoding="utf-8").read()
check("每週一台灣 10:27（UTC 02:27）、可手動執行", "cron: '27 2 * * 1'" in wf2 and "workflow_dispatch:" in wf2)
check("和手動貼文同一個 concurrency（都寫 threads-manual 分支）", "group: threads-manual" in wf2 and "group: threads-manual" in wf)

print(f"\n=== {sum(results)}/{len(results)} 通過 ===")
sys.exit(0 if all(results) else 1)
