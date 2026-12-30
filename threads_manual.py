#!/usr/bin/env python3
"""
政治解盲：Threads 手動貼文（每週幕後文等），用官方 Threads API 發，不用瀏覽器。

背景：12/12 Threads 要求真人驗證，最可能是瀏覽器自動化觸發的（推論）。使用者 12/13 決定：
幕後文改成「Claude 擬稿 → 使用者在對話裡回『發』→ 程式用官方 API 發」（《程式維護交接單20261213v1》第二節）。

用法（GitHub Actions「Threads Manual Post」，手動執行 workflow_dispatch）：
  輸入：text（主文）、reply（第 2 則，掛在主文底下，可留空）、topic_tag（話題標籤，可留空）、
        kind（類型，預設「幕後文」）、dry_run（預設 true＝只檢查、不發文）、request_id（排程用來對應這次執行）
  dry_run=true：檢查字數、標籤、權杖帳號、24 小時發文額度，順便試讀洞察（insights）權限；不發文。
  dry_run=false：照上面檢查，通過才發主文 → 主文底下發第 2 則；每一步失敗就停，不重試、不改用其他方式補發。

紀錄：threads-manual 分支的 manual_posts.json（保留歷史；和晚報的 threads-cards／posted.json 分開）。
  每筆：request_id、類型、時間、dry_run、狀態、主文與第 2 則的 ID／連結／發佈後讀回的全文是否一致、錯誤原因。
  不記權杖。這個分支在公開庫，任何人都看得到（內容本來就是公開貼文）。

每週成效（python threads_manual.py insights，GitHub Actions「Threads Insights」每週一 10:27 台北）：
  用官方洞察 API（threads_manage_insights，12/13 dry-run 確認讀得到）讀晚報（threads-cards/posted.json）和手動貼文
  （manual_posts.json）每篇的瀏覽、讚、回覆、轉發、引用，加上帳號的粉絲數和過去 7 天瀏覽，
  存到 threads-manual 分支的 insights.json（保留最近 26 次）。營運不用再開 Threads 網頁查。

本機測試：python tests/run_tests.py（tests/test_threads_manual.py，用假的 Threads API）
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

import threads_post as tp

TW_TZ = timezone(timedelta(hours=8))
BRANCH = "threads-manual"
RECORD_FILE = "manual_posts.json"
MAX_WEIGHT = 500          # Threads 官方上限 500 字元（emoji 以 UTF-8 位元組計，算法同 threads_post.text_weight）
MAX_RECORDS = 200
INSIGHT_METRICS = "views,likes,replies,reposts,quotes"
INSIGHTS_FILE = "insights.json"
COMMENT_DAYS = 14   # 在別人貼文底下的留言，讀最近幾天
MAX_SNAPSHOTS = 26
ACCOUNT_METRICS = "views,likes,replies,reposts,quotes,followers_count"


# ==========================================
# 1. 檢查輸入
# ==========================================
def norm(s):
    return (s or "").replace("\r\n", "\n").replace("\r", "\n").strip()


def clean_tag(tag):
    """話題標籤：可帶 #，存成不帶 #。官方限制 1–50 字、不可含 . 和 &。回傳 (標籤, 錯誤)。"""
    t = norm(tag).lstrip("#").strip()
    if not t:
        return "", None
    if len(t) > 50:
        return t, f"話題標籤超過 50 字（{len(t)} 字）"
    if re.search(r"[.&\s]", t):
        return t, "話題標籤不可以有 .、& 或空白"
    return t, None


def validate(text, reply, tag):
    """回傳 (問題清單, 乾淨的 text, reply, tag)。"""
    text, reply = norm(text), norm(reply)
    tag, tag_err = clean_tag(tag)
    problems = []
    if not text:
        problems.append("主文是空的")
    for name, s in (("主文", text), ("第 2 則", reply)):
        w = tp.text_weight(s)
        if w > MAX_WEIGHT:
            problems.append(f"{name}超過 {MAX_WEIGHT} 字（{w} 字，emoji 以 UTF-8 位元組計）")
    if tag_err:
        problems.append(tag_err)
    return problems, text, reply, tag


def text_sha(text):
    return hashlib.sha256(norm(text).encode("utf-8")).hexdigest()[:16]


def already_posted(records, sha):
    """同一段主文已經真的發過（不算 dry-run 和失敗的）就不再發，避免重複執行時重發。"""
    return next((r for r in records if not r.get("dry_run") and r.get("text_sha") == sha
                 and r.get("main", {}).get("id")), None)


# ==========================================
# 2. 紀錄（threads-manual 分支，保留歷史）
# ==========================================
def git(*args, data=None):
    return tp.git(*args, data=data)


class Records:
    def __init__(self, branch=BRANCH):
        self.branch, self.parent, self.tree = branch, None, {}
        r = subprocess.run(["git", "fetch", "--depth=1", "origin", branch], capture_output=True)
        if r.returncode == 0:
            self.parent = git("rev-parse", "FETCH_HEAD").decode().strip()
            for line in git("ls-tree", self.parent).decode().splitlines():
                meta, name = line.split("\t", 1)
                self.tree[name] = meta.split()[2]

    def load(self):
        sha = self.tree.get(RECORD_FILE)
        if not sha:
            return []
        try:
            return json.loads(git("cat-file", "blob", sha).decode("utf-8")).get("posts", [])
        except (RuntimeError, ValueError, AttributeError):
            return []

    def save(self, posts, message):
        data = (json.dumps({"posts": posts[:MAX_RECORDS]}, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
        return self.save_file(RECORD_FILE, data, message)

    def save_file(self, name, data, message):
        tree = dict(self.tree)
        tree[name] = git("hash-object", "-w", "--stdin", data=data).decode().strip()
        listing = "".join(f"100644 blob {s}\t{n}\n" for n, s in sorted(tree.items()))
        tree_sha = git("mktree", data=listing.encode()).decode().strip()
        args = ["commit-tree", tree_sha, "-m", message] + (["-p", self.parent] if self.parent else [])
        commit = git(*args).decode().strip()
        git("push", "origin", f"{commit}:refs/heads/{self.branch}")
        self.parent, self.tree = commit, tree
        return commit


# ==========================================
# 3. Threads API（可替換，測試用假的）
# ==========================================
def publish_once(api, wait, uid, token, **params):
    """建立容器 → 等處理完成 → 發佈。只做一次，失敗就丟出錯誤（不重試）。"""
    cid = api("POST", f"{uid}/threads", token, **params)["id"]
    wait(cid, token)
    return api("POST", f"{uid}/threads_publish", token, creation_id=cid)["id"]


def read_back(api, token, media_id, expected):
    """發佈後讀回連結和全文，逐字比對（只比換行統一後的文字）。"""
    got = api("GET", media_id, token, fields="permalink,text")
    return {"id": media_id, "permalink": got.get("permalink", ""), "text_match": norm(got.get("text")) == norm(expected)}


def check_account(api, token, expected_username):
    me = api("GET", "me", token, fields="id,username")
    if me.get("username") != expected_username:
        raise RuntimeError(f"權杖帳號是 @{me.get('username')}，不是 @{expected_username}，停止")
    lim = api("GET", f"{me['id']}/threads_publishing_limit", token, fields="quota_usage,config")
    d = (lim.get("data") or [{}])[0]
    used = d.get("quota_usage")
    total = (d.get("config") or {}).get("quota_total")
    return me["id"], used, total


def try_insights(api, token, media_id):
    """試讀單篇洞察（需要 threads_manage_insights 權限）。回傳一行文字，不丟錯誤。"""
    if not media_id:
        return "沒有可以試讀的貼文"
    try:
        body = api("GET", f"{media_id}/insights", token, metric=INSIGHT_METRICS)
        vals = {d.get("name"): (d.get("values") or [{}])[0].get("value") for d in body.get("data", [])}
        return "可以讀：" + "、".join(f"{k}={v}" for k, v in vals.items())
    except Exception as e:
        return f"讀不到：{e}"


# ==========================================
# 4. 主流程
# ==========================================
def run(req, api, wait, records, token, expected_username="unblindnews", sample_media_id=None, now=None,
        checkpoint=None):
    """req：text、reply、topic_tag、kind、dry_run、request_id。回傳 (紀錄, Summary 行)。
    records：舊紀錄（list，新的在前）；最後的紀錄由呼叫端存。
    checkpoint(rec)：主文發成功時先呼叫一次（讓呼叫端先存紀錄，避免第 2 則失敗時重發主文）。"""
    now = now or datetime.now(TW_TZ)
    problems, text, reply, tag = validate(req.get("text"), req.get("reply"), req.get("topic_tag"))
    rec = {"request_id": str(req.get("request_id") or "")[:60], "kind": (norm(req.get("kind")) or "幕後文")[:20],
           "at": now.strftime("%Y-%m-%d %H:%M"), "dry_run": bool(req.get("dry_run", True)),
           "text_sha": text_sha(text), "topic_tag": tag,
           "weight": {"main": tp.text_weight(text), "reply": tp.text_weight(reply)},
           "status": "", "main": {}, "reply": {}, "errors": []}
    lines = [f"### Threads 手動貼文：{'dry-run（不發文）' if rec['dry_run'] else '發文'}｜{rec['kind']}",
             f"- request_id：{rec['request_id'] or '（沒填）'}",
             f"- 字數：主文 {rec['weight']['main']}／{MAX_WEIGHT}，第 2 則 {rec['weight']['reply']}／{MAX_WEIGHT}"
             f"｜話題標籤：{tag or '（沒有）'}"]

    def done(status, err=None):
        rec["status"] = status
        if err:
            rec["errors"].append(str(err)[:300])
            lines.append(f"- ❌ {err}")
        lines.insert(1, f"- 結果：{status}")
        return rec, lines

    if problems:
        return done("rejected", "；".join(problems))
    dup = already_posted(records, rec["text_sha"])
    if dup:
        return done("rejected", f"同一段主文 {dup.get('at')} 已經發過：{dup.get('main', {}).get('permalink')}")
    if not token:
        if rec["dry_run"]:
            lines.append("- 權杖檢查：沒有提供 THREADS_ACCESS_TOKEN，略過")
            return done("dry_run_ok")
        return done("failed", "找不到 THREADS_ACCESS_TOKEN（GitHub Secrets）")

    try:
        uid, used, total = check_account(api, token, expected_username)
    except Exception as e:
        return done("failed", f"權杖檢查失敗：{e}")
    lines.append(f"- 權杖檢查：@{expected_username}｜24 小時內已發 {used}／{total} 則")
    need = 2 if reply else 1
    if isinstance(used, int) and isinstance(total, int) and used + need > total:
        return done("failed", f"24 小時發文額度不夠（已用 {used}／{total}）")

    if rec["dry_run"]:
        rec["insights"] = try_insights(api, token, sample_media_id)
        lines.append(f"- 洞察（insights）試讀：{rec['insights']}")
        lines += ["", "**主文**", "```", text, "```"] + (["", "**第 2 則**", "```", reply, "```"] if reply else [])
        return done("dry_run_ok")

    params = {"media_type": "TEXT", "text": text}
    if tag:
        params["topic_tag"] = tag
    try:
        main_id = publish_once(api, wait, uid, token, **params)
    except Exception as e:
        return done("failed", f"主文發佈失敗（沒有重試）：{e}")
    try:
        rec["main"] = read_back(api, token, main_id, text)
    except Exception as e:
        rec["main"] = {"id": main_id, "permalink": "", "text_match": None}
        rec["errors"].append(f"主文讀回失敗：{e}"[:300])
    lines.append(f"- 主文：{rec['main'].get('permalink') or main_id}｜讀回全文一致：{rec['main'].get('text_match')}")
    rec["status"] = "main_posted"
    if checkpoint:
        checkpoint(dict(rec))

    if reply:
        try:
            reply_id = publish_once(api, wait, uid, token, media_type="TEXT", text=reply, reply_to_id=main_id)
        except Exception as e:
            return done("reply_failed", f"第 2 則發佈失敗（沒有重試；主文已發）：{e}")
        try:
            rec["reply"] = read_back(api, token, reply_id, reply)
        except Exception as e:
            rec["reply"] = {"id": reply_id, "permalink": "", "text_match": None}
            rec["errors"].append(f"第 2 則讀回失敗：{e}"[:300])
        lines.append(f"- 第 2 則：{rec['reply'].get('permalink') or reply_id}｜讀回全文一致：{rec['reply'].get('text_match')}")
    mismatch = [n for n, k in (("主文", "main"), ("第 2 則", "reply"))
                if rec[k] and rec[k].get("text_match") is False]
    if mismatch:
        return done("posted_text_mismatch", "、".join(mismatch) + " 讀回的全文和輸入不一樣，請人工到 Threads 看")
    return done("posted")



def metric_values(body):
    """洞察 API 回傳 → {名稱: 數字}。時間序列（values）加總；總數（total_value）直接取。"""
    out = {}
    for d in (body or {}).get("data", []):
        name = d.get("name")
        if "total_value" in d:
            out[name] = (d.get("total_value") or {}).get("value")
        else:
            vals = [v.get("value") for v in d.get("values") or [] if isinstance(v.get("value"), (int, float))]
            out[name] = sum(vals) if vals else None
    return out


def collect_comments(api, token, uid, own_ids, now=None, days=COMMENT_DAYS):
    """本帳號最近 days 天在「別人貼文」底下的留言和每則洞察（只讀）。回傳 (留言清單, 錯誤文字或 None)。
    自己貼文底下的第 2 則不算；分不出原貼文是誰的，就照列並標 root_unknown。只存網址和數字，不存留言內容。"""
    now = now or datetime.now(TW_TZ)
    since = int(now.timestamp()) - days * 24 * 3600
    try:
        body = api("GET", f"{uid}/replies", token, fields="id,permalink,timestamp,root_post", since=since, limit=100)
    except Exception as e:
        return [], str(e)[:200]
    out = []
    for d in body.get("data", []):
        root = (d.get("root_post") or {}).get("id")
        if root and str(root) in own_ids:
            continue
        c = {"kind": "留言", "media_id": d.get("id"), "posted_at": d.get("timestamp"), "permalink": d.get("permalink")}
        if not root:
            c["root_unknown"] = True
        try:
            c.update(metric_values(api("GET", f"{d['id']}/insights", token, metric=INSIGHT_METRICS)))
        except Exception as e:
            c["error"] = str(e)[:200]
        out.append(c)
    return out, None


def collect_insights(api, token, uid, evening_posts, manual_posts, now=None):
    """讀每篇洞察和帳號洞察，回傳一次快照。單篇讀不到就記錯誤、繼續下一篇（唯讀，不影響任何貼文）。"""
    now = now or datetime.now(TW_TZ)
    posts = [{"kind": "晚報", "id": p.get("id"), "media_id": p.get("media_id"), "posted_at": p.get("posted_at"),
              "permalink": p.get("permalink"), "topic_tag": p.get("topic_tag"), "tag_group": p.get("tag_group")}
             for p in evening_posts if p.get("media_id")]
    posts += [{"kind": r.get("kind") or "手動", "id": r.get("request_id"), "media_id": r.get("main", {}).get("id"),
               "posted_at": r.get("at"), "permalink": r.get("main", {}).get("permalink"), "topic_tag": r.get("topic_tag")}
              for r in manual_posts if not r.get("dry_run") and r.get("main", {}).get("id")]
    errors = 0
    for p in posts:
        try:
            p.update(metric_values(api("GET", f"{p['media_id']}/insights", token, metric=INSIGHT_METRICS)))
        except Exception as e:
            p["error"] = str(e)[:200]
            errors += 1
    account = {}
    try:
        until = int(now.timestamp())
        account = metric_values(api("GET", f"{uid}/threads_insights", token, metric=ACCOUNT_METRICS,
                                    since=until - 7 * 24 * 3600, until=until))
    except Exception as e:
        account = {"error": str(e)[:200]}
    comments, comments_error = collect_comments(api, token, uid, {str(p["media_id"]) for p in posts}, now=now)
    snap = {"at": now.strftime("%Y-%m-%d %H:%M"), "account_7d": account, "posts": posts, "errors": errors,
            "comments": comments}
    if comments_error:
        snap["comments_error"] = comments_error
    return snap


def insights_main():
    token = os.environ.get("THREADS_ACCESS_TOKEN", "").strip()
    if not token:
        sys.exit("找不到 THREADS_ACCESS_TOKEN（GitHub Secrets）")
    me = tp.api("GET", "me", token, fields="id,username")
    if me.get("username") != tp.EXPECTED_USERNAME:
        sys.exit(f"權杖帳號是 @{me.get('username')}，不是 @{tp.EXPECTED_USERNAME}，停止")
    store = Records()
    evening = tp.load_state().get("posted", [])
    snap = collect_insights(tp.api, token, me["id"], evening, store.load())
    old = []
    sha = store.tree.get(INSIGHTS_FILE)
    if sha:
        try:
            old = json.loads(git("cat-file", "blob", sha).decode("utf-8")).get("snapshots", [])
        except (RuntimeError, ValueError, AttributeError):
            old = []
    data = (json.dumps({"snapshots": ([snap] + old)[:MAX_SNAPSHOTS]}, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    store.save_file(INSIGHTS_FILE, data, f"insights {snap['at']}")
    a = snap["account_7d"]
    lines = [f"### Threads 每週成效（{snap['at']}）",
             f"- 帳號：粉絲 {a.get('followers_count')}｜過去 7 天瀏覽 {a.get('views')}、讚 {a.get('likes')}、回覆 {a.get('replies')}"
             + (f"｜⚠️ {a['error']}" if a.get("error") else ""),
             f"- 讀了 {len(snap['posts'])} 篇，{snap['errors']} 篇讀不到",
             "", "| 類型 | 期別／編號 | 發文時間 | 瀏覽 | 讚 | 回覆 | 標籤 |", "|---|---|---|---|---|---|---|"]
    for p in snap["posts"][:30]:
        lines.append(f"| {p['kind']} | {p.get('id')} | {p.get('posted_at')} | {p.get('views', '－')} | {p.get('likes', '－')} "
                     f"| {p.get('replies', '－')} | {p.get('topic_tag') or ''} |")
    if snap.get("comments_error"):
        lines += ["", f"- ⚠️ 留言讀不到：{snap['comments_error']}"]
    else:
        lines += ["", f"**最近 {COMMENT_DAYS} 天在別人貼文底下的留言：{len(snap['comments'])} 則**", "",
                  "| 留言時間 | 瀏覽 | 讚 | 回覆 | 連結 |", "|---|---|---|---|---|"]
        for c in snap["comments"]:
            lines.append(f"| {c.get('posted_at')} | {c.get('views', '－')} | {c.get('likes', '－')} "
                         f"| {c.get('replies', '－')} | {c.get('permalink') or ''} |")
    lines.append(f"\n- 紀錄：https://raw.githubusercontent.com/{os.environ.get('GITHUB_REPOSITORY', 'unblind-tw/tw-news-analyzer')}"
                 f"/{BRANCH}/{INSIGHTS_FILE}")
    tp.summary(lines)


def main():
    if sys.argv[1:2] == ["insights"]:
        return insights_main()
    req = {
        "text": os.environ.get("MANUAL_TEXT", ""),
        "reply": os.environ.get("MANUAL_REPLY", ""),
        "topic_tag": os.environ.get("MANUAL_TOPIC_TAG", ""),
        "kind": os.environ.get("MANUAL_KIND", "幕後文"),
        "dry_run": (os.environ.get("MANUAL_DRY_RUN", "true").strip().lower() != "false"),
        "request_id": os.environ.get("MANUAL_REQUEST_ID", ""),
    }
    token = os.environ.get("THREADS_ACCESS_TOKEN", "").strip()
    store = Records()
    records = store.load()
    # 試讀洞察用：晚報最新一篇（threads-cards 分支的 posted.json）
    sample = None
    if req["dry_run"]:
        try:
            sample = (tp.load_state().get("posted") or [{}])[0].get("media_id")
        except Exception:
            sample = None

    def checkpoint(rec):
        store.save([rec] + records, f"manual {rec['request_id'] or rec['text_sha']} main posted")

    def wait(cid, tok):
        tp.wait_container(cid, tok)

    rec, lines = run(req, tp.api, wait, records, token, tp.EXPECTED_USERNAME, sample, checkpoint=checkpoint)
    store.save([rec] + records, f"manual {rec['request_id'] or rec['text_sha']} {rec['status']}")
    lines.append(f"- 紀錄：https://raw.githubusercontent.com/{os.environ.get('GITHUB_REPOSITORY', 'unblind-tw/tw-news-analyzer')}"
                 f"/{BRANCH}/{RECORD_FILE}")
    tp.summary(lines)
    if rec["status"] not in ("posted", "dry_run_ok"):
        sys.exit(1)


if __name__ == "__main__":
    main()
