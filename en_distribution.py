# -*- coding: utf-8 -*-
"""
英文版發送：Bluesky 自動發文、Buttondown 電子報、每週追蹤
==========================================================

用法（GitHub Actions 的 English Distribution／English Weekly 流程會呼叫）：
  python en_distribution.py bluesky       每期英文版產生後：最新一期發一則（或產生草稿）
  python en_distribution.py newsletter    晚上（台灣 18:00 後）：當天能顯示的英文期別合成一封信
  python en_distribution.py weekly        每週：記電子報訂閱數、Bluesky 追蹤者數
  加 --local：只印出內容，不連網、不寫紀錄（本機檢查用）

開關（GitHub Variables；流程裡沒設定時當成 preview）：
  BLUESKY_AUTOPOST = off／preview／on
  EN_NEWSLETTER    = off／preview／on
  - off：完全不動。
  - preview：Bluesky 只產生貼文草稿、寫進紀錄，不發文（會登入檢查帳號並補上自動帳號標籤）；
             電子報只在 Buttondown 建「草稿」，不寄出。
  - on：Bluesky 真的發文；電子報真的寄給訂閱者。這是公開內容，改 on 之前要使用者同意。

只發「能在 /en 顯示」的期別（和 unblind-ops/site/en.html 的 usable() 同一個規則）：
  有 review 欄位（v5 以後）、review.status 不是 flagged、有標題和內容。

紀錄放在 en-outbox 分支（不影響 main，也不會被自動合併擋下）：
  posted_en.json     Bluesky 每期的草稿或貼文
  newsletter_en.json 電子報每天的草稿或寄送，以及訂閱數
  weekly_en.json     每週追蹤
帳號名稱、應用程式密碼、金鑰都從 Secrets 讀；程式不印出、也不寫進紀錄。
不做：自動追蹤、按讚、回覆、轉發（Bluesky 開發者規範）。
"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import requests

TW_TZ = timezone(timedelta(hours=8))
EN_FILE = "news_history_en.json"
SITE = "https://unblindnews.com"
METHOD_TEXT = "unblindnews.com/en-method"
METHOD_URL = SITE + "/en-method"
OUTBOX_BRANCH = "en-outbox"
POSTED_FILE = "posted_en.json"
NEWSLETTER_FILE = "newsletter_en.json"
WEEKLY_FILE = "weekly_en.json"

BSKY_ENTRYWAY = "https://bsky.social"
BSKY_PUBLIC = "https://public.api.bsky.app"
POST_MAX_GRAPHEMES = 300   # app.bsky.feed.post：300 graphemes（字元）且 3000 bytes
POST_MAX_BYTES = 3000
POST_MAX_AGE_HOURS = 8     # 最新一期超過這麼久就不補發（例如英文版產生失敗時，不把上一期拿來重發）
BUTTONDOWN_API = "https://api.buttondown.com/v1"
BUTTONDOWN_VERSION = "2026-04-01"  # 這一版起建立信件預設是草稿；寄出要明確指定 about_to_send
NEWSLETTER_FROM_HOUR = 18          # 台灣時間 18:00 以後才組當天的信（晚報英文版約 19:00 產生）
FREE_PLAN_LIMIT = 100
SUBSCRIBER_ALERT = 80              # 到 80 人在紀錄標記，營運提醒使用者決定付費或暫停
KEEP_RECORDS = 120

CAMP_LABEL = {
    "blue": "Blue-leaning",
    "green": "Green-leaning",
    "white": "White-leaning (third force)",
    "neutral": "Public, wire and commercial",
    "unclassified": "Unclassified",
}
CAMP_ORDER = ["blue", "green", "white", "neutral", "unclassified"]


# ==========================================
# 0. 共用
# ==========================================
def mode_of(name):
    m = (os.environ.get(name) or "off").strip().lower()
    return m if m in ("off", "preview", "on") else "off"


def now_tw():
    return datetime.now(TW_TZ)


def load_en(path=EN_FILE):
    try:
        with open(path, encoding="utf-8") as fp:
            data = json.load(fp)
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def unusable_reason(e):
    """能在 /en 顯示就回 None；不能就回原因（和 en.html 的 usable() 同一個規則）。"""
    if not isinstance(e, dict):
        return "資料格式不對"
    if not isinstance(e.get("review"), dict):
        return "v5 以前的期別（沒有 review）"
    if e["review"].get("status") == "flagged":
        return "AI 對照檢查標成 flagged"
    if not (e.get("id") and e.get("headline") and e.get("what_all_sides_report")):
        return "缺標題或內容"
    return None


def usable(e):
    return unusable_reason(e) is None


def entry_time(e):
    s = str(e.get("generated_at") or e.get("date_str") or "")
    try:
        return datetime.strptime(s[:16], "%Y-%m-%d %H:%M").replace(tzinfo=TW_TZ)
    except ValueError:
        return None


def en_url(e):
    return f"{SITE}/en#{e['id']}"


def edition_name(e):
    p = str(e.get("period_en") or "").strip()
    return p[:1].upper() + p[1:] if p else "Edition"


def clean(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def cut_words(s, limit):
    """在字詞邊界截斷，超過才加「…」。limit 以字元（code point）計。"""
    s = clean(s)
    if len(s) <= limit:
        return s
    cut = s[:limit - 1]
    if " " in cut:
        cut = cut[:cut.rfind(" ")]
    return cut.rstrip(" ,;:.-—") + "…"


def cut_phrase(s, limit):
    """和 cut_words 一樣，但盡量在子句邊界（逗號、while、and、that…）截斷，讀起來比較完整。"""
    s = clean(s)
    if len(s) <= limit:
        return s
    head = s[:limit - 1]
    best = -1
    for m in re.finditer(r",\s|\s(?:while|and|as|after|before|amid|but|which|that|over|to|for)\s", head):
        best = m.start()
    if best >= int(limit * 0.55):
        return head[:best].rstrip(" ,;:.-—") + "…"
    return cut_words(s, limit)


def summary(lines):
    text = "\n".join(lines) + "\n"
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as fp:
            fp.write(text)
    print(text)


def keep_secret_out(text, *secrets):
    """萬一錯誤訊息帶到密碼或權杖，換成 ***（紀錄和 log 都不留）。"""
    text = str(text)
    for s in secrets:
        if s and len(s) >= 4:
            text = text.replace(s, "***")
    return text


# ==========================================
# 1. en-outbox 分支（紀錄檔）
# ==========================================
def git(*args, data=None):
    env = dict(os.environ)
    env.setdefault("GIT_AUTHOR_NAME", "News Analyzer Bot")
    env.setdefault("GIT_AUTHOR_EMAIL", "action@github.com")
    env.setdefault("GIT_COMMITTER_NAME", "News Analyzer Bot")
    env.setdefault("GIT_COMMITTER_EMAIL", "action@github.com")
    r = subprocess.run(["git", *args], input=data, capture_output=True, env=env)
    if r.returncode != 0:
        raise RuntimeError(f"git {args[0]} 失敗：{r.stderr.decode(errors='ignore')[:300]}")
    return r.stdout


class Outbox:
    """en-outbox 分支：讀紀錄、改幾個檔、在原分支上加一個 commit 推回去（保留歷史）。"""

    def __init__(self):
        self.parent = None
        self.tree = {}  # 檔名 → blob sha
        r = subprocess.run(["git", "fetch", "--depth=1", "origin", OUTBOX_BRANCH], capture_output=True)
        if r.returncode == 0:
            self.parent = git("rev-parse", "FETCH_HEAD").decode().strip()
            for line in git("ls-tree", self.parent).decode().splitlines():
                meta, name = line.split("\t", 1)
                self.tree[name] = meta.split()[2]

    def read(self, name, default):
        sha = self.tree.get(name)
        if not sha:
            return default
        try:
            return json.loads(git("cat-file", "blob", sha).decode("utf-8"))
        except (RuntimeError, ValueError):
            return default

    def save(self, files, message):
        tree = dict(self.tree)
        for name, obj in files.items():
            data = (json.dumps(obj, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
            tree[name] = git("hash-object", "-w", "--stdin", data=data).decode().strip()
        listing = "".join(f"100644 blob {sha}\t{name}\n" for name, sha in sorted(tree.items()))
        tree_sha = git("mktree", data=listing.encode()).decode().strip()
        args = ["commit-tree", tree_sha, "-m", message]
        if self.parent:
            args += ["-p", self.parent]
        commit = git(*args).decode().strip()
        git("push", "origin", f"{commit}:refs/heads/{OUTBOX_BRANCH}")
        self.parent, self.tree = commit, tree
        return commit


def outbox_url(name):
    repo = os.environ.get("GITHUB_REPOSITORY", "unblind-tw/tw-news-analyzer")
    return f"https://raw.githubusercontent.com/{repo}/{OUTBOX_BRANCH}/{name}"


# ==========================================
# 2. Bluesky
# ==========================================
def utf8_len(s):
    return len(s.encode("utf-8"))


def post_fits(text):
    # 以 code point 計算一定不少於 grapheme 數，所以 code point ≤ 300 就保證不超過官方的 300 graphemes
    return len(text) <= POST_MAX_GRAPHEMES and utf8_len(text) <= POST_MAX_BYTES


def framing_line(e, budget):
    """各方框架差異的一句重點：優先「藍營…；綠營…」，放不下就兩邊平均截短（不偏一邊）。"""
    fr = {f.get("camp"): clean(f.get("summary")) for f in (e.get("framing") or [])
          if isinstance(f, dict) and f.get("summary") and f.get("camp") in CAMP_LABEL}
    camps = [c for c in ("blue", "green") if c in fr]
    if len(camps) < 2:
        camps = [c for c in CAMP_ORDER if c in fr][:2]
    if not camps:
        return cut_words(e.get("what_all_sides_report"), budget)

    def part(i, c, text):
        text = text.rstrip(".")
        verb = text[:1].lower() + text[1:]
        label = CAMP_LABEL[c] if i == 0 else CAMP_LABEL[c][:1].lower() + CAMP_LABEL[c][1:]
        return f"{label} outlets {verb}"

    parts = [part(i, c, fr[c]) for i, c in enumerate(camps)]
    line = "; ".join(parts) + "."
    if len(line) <= budget:
        return line
    room = budget - 2 * (len(parts) - 1) - 1
    each = room // len(parts)
    if each < 40:  # 兩邊都放會太短：只放第一邊
        return cut_words(parts[0], budget - 1) if len(parts[0]) + 1 > budget else parts[0] + "."
    if len(parts) == 2 and min(len(p) for p in parts) < each:  # 一邊較短：剩下的空間給另一邊
        short = min(parts, key=len)
        limits = [len(p) if p is short else room - len(short) for p in parts]
    else:
        limits = [each] * len(parts)
    cut = [cut_phrase(p, n) for p, n in zip(parts, limits)]
    return "; ".join(cut) + ("" if cut[-1].endswith("…") else ".")


def build_post(e):
    """回傳 Bluesky 貼文 record（不含 createdAt）。"""
    headline = clean(e["headline"])
    footer = f"AI-generated · method: {METHOD_TEXT}"
    budget = POST_MAX_GRAPHEMES - len(headline) - len(footer) - 4  # 兩個空行
    body = framing_line(e, max(budget, 0)) if budget >= 40 else ""
    text = "\n\n".join(x for x in (headline, body, footer) if x)
    if not post_fits(text):  # 標題特別長時的保險：只留標題（截短）和揭露
        text = cut_words(headline, POST_MAX_GRAPHEMES - len(footer) - 2) + "\n\n" + footer
    start = utf8_len(text) - utf8_len(METHOD_TEXT)
    facets = [{
        "index": {"byteStart": start, "byteEnd": start + utf8_len(METHOD_TEXT)},
        "features": [{"$type": "app.bsky.richtext.facet#link", "uri": METHOD_URL}],
    }]
    embed = {
        "$type": "app.bsky.embed.external",
        "external": {
            "uri": en_url(e),
            "title": cut_words(headline, 300),
            "description": cut_words(e.get("what_all_sides_report"), 300),
        },
    }
    return {"$type": "app.bsky.feed.post", "text": text, "facets": facets,
            "langs": ["en"], "embed": embed}


def pick_bluesky(history, state, mode, now):
    """回傳 (要處理的期別 or None, 原因)。只看最新一期；preview 和 on 的「已處理」分開算。"""
    if not history:
        return None, "news_history_en.json 沒有資料"
    e = history[0]
    why = unusable_reason(e)
    if why:
        return None, f"最新一期 {e.get('id')} 不能在 /en 顯示（{why}），不發"
    t = entry_time(e)
    if t and now - t > timedelta(hours=POST_MAX_AGE_HOURS):
        return None, f"最新一期 {e['id']} 已超過 {POST_MAX_AGE_HOURS} 小時，不補發"
    done = ("posted",) if mode == "on" else ("draft", "posted")
    recs = [r for r in state.get("posted", []) if r.get("status") in done]
    if any(r.get("id") == e["id"] for r in recs):
        return None, f"{e['id']} 已經{'發過' if mode == 'on' else '產生過草稿'}"
    slot = (str(e.get("date_str", ""))[:10], e.get("period"))
    if any((str(r.get("date", "")), r.get("period")) == slot for r in recs):
        return None, f"{slot[0]} {slot[1]} 已經處理過（重跑的報告不再重發）"
    return e, f"{'發文' if mode == 'on' else '產生草稿'}：{e['id']} {e['headline']}"


class Bluesky:
    def __init__(self, handle, password):
        self.handle, self.password = handle, password
        self.pds, self.did, self.jwt = BSKY_ENTRYWAY, None, None

    def _call(self, method, path, base=None, **kw):
        url = f"{base or self.pds}/xrpc/{path}"
        headers = kw.pop("headers", {})
        if self.jwt:
            headers["Authorization"] = f"Bearer {self.jwt}"
        try:
            r = requests.request(method, url, headers=headers, timeout=30, **kw)
        except requests.RequestException as ex:
            raise RuntimeError(f"Bluesky {path} 連線失敗：{type(ex).__name__}") from None
        if r.status_code >= 400:
            try:
                err = r.json()
                msg = f"{err.get('error')}: {err.get('message')}"
            except ValueError:
                msg = r.text[:200]
            raise RuntimeError(f"Bluesky {path} 失敗（HTTP {r.status_code}）："
                               + keep_secret_out(msg, self.password, self.jwt))
        return r.json() if r.content else {}

    def login(self):
        d = self._call("POST", "com.atproto.server.createSession", base=BSKY_ENTRYWAY,
                       json={"identifier": self.handle, "password": self.password})
        self.did, self.jwt = d["did"], d["accessJwt"]
        for s in (d.get("didDoc") or {}).get("service", []):
            if str(s.get("id", "")).endswith("#atproto_pds") and s.get("serviceEndpoint"):
                self.pds = s["serviceEndpoint"].rstrip("/")
        return self.did

    def ensure_bot_label(self):
        """atproto 官方機器人教學：在個人檔案加自我標籤 bot（labels.values 裡的 {val: 'bot'}）。
        已經有就不動；其他欄位（名稱、頭貼、簡介）原樣保留。回傳 'already' 或 'added'。"""
        try:
            cur = self._call("GET", "com.atproto.repo.getRecord",
                             params={"repo": self.did, "collection": "app.bsky.actor.profile", "rkey": "self"})
            value, cid = dict(cur.get("value") or {}), cur.get("cid")
        except RuntimeError as ex:
            if "RecordNotFound" not in str(ex) and "HTTP 400" not in str(ex):
                raise
            value, cid = {}, None
        labels = value.get("labels") or {}
        vals = list(labels.get("values") or []) if labels.get("$type") == "com.atproto.label.defs#selfLabels" else []
        if any(v.get("val") == "bot" for v in vals):
            return "already"
        value["$type"] = "app.bsky.actor.profile"
        value["labels"] = {"$type": "com.atproto.label.defs#selfLabels", "values": vals + [{"val": "bot"}]}
        body = {"repo": self.did, "collection": "app.bsky.actor.profile", "rkey": "self", "record": value}
        if cid:
            body["swapRecord"] = cid
        self._call("POST", "com.atproto.repo.putRecord", json=body)
        return "added"

    def post(self, record):
        rec = dict(record)
        rec["createdAt"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")[:-4] + "Z"
        d = self._call("POST", "com.atproto.repo.createRecord",
                       json={"repo": self.did, "collection": "app.bsky.feed.post", "record": rec})
        rkey = d["uri"].rsplit("/", 1)[-1]
        return d["uri"], f"https://bsky.app/profile/{self.did}/post/{rkey}"


def bluesky_record(e, post, mode, status, now, uri="", url=""):
    return {
        "id": e["id"], "date": str(e.get("date_str", ""))[:10], "period": e.get("period"),
        "headline": e.get("headline"), "mode": mode, "status": status,
        "at": now.strftime("%Y-%m-%d %H:%M"), "link": en_url(e),
        "text": post["text"], "chars": len(post["text"]),
        "card": post["embed"]["external"], "post_uri": uri, "post_url": url,
    }


def run_bluesky(args):
    mode = mode_of("BLUESKY_AUTOPOST")
    history = load_en()
    now = now_tw()
    if "--local" in args:
        e = next((x for x in history if usable(x)), None)
        if not e:
            sys.exit("沒有能在 /en 顯示的期別")
        p = build_post(e)
        print(p["text"], f"\n\n（{len(p['text'])}／{POST_MAX_GRAPHEMES} 字元）\n連結卡：",
              json.dumps(p["embed"]["external"], ensure_ascii=False, indent=1))
        return
    if mode == "off":
        print("BLUESKY_AUTOPOST=off，不動")
        return

    box = Outbox()
    state = box.read(POSTED_FILE, {"posted": []})
    e, reason = pick_bluesky(history, state, mode, now)
    print(reason)
    if not e:
        summary([f"### Bluesky：略過", f"- {reason}"])
        return
    post = build_post(e)

    handle = os.environ.get("BLUESKY_HANDLE", "").strip()
    password = os.environ.get("BLUESKY_APP_PASSWORD", "").strip()
    lines = [f"### Bluesky：{'預覽草稿（未發文）' if mode == 'preview' else '自動發文'}",
             f"- 期別：{e['id']} {e.get('period', '')}｜連結：{en_url(e)}",
             f"- 字數：{len(post['text'])}／{POST_MAX_GRAPHEMES}（{utf8_len(post['text'])}／{POST_MAX_BYTES} bytes）"]
    bsky = None
    if handle and password:
        try:
            bsky = Bluesky(handle, password)
            bsky.login()
            label = bsky.ensure_bot_label()
            lines.append(f"- 登入：✅｜自動帳號標籤（bot）：{'已經有' if label == 'already' else '剛加上'}")
        except Exception as ex:  # noqa: BLE001
            msg = keep_secret_out(ex, password, getattr(bsky, "jwt", None))
            if mode == "on":
                raise RuntimeError(f"Bluesky 登入或標籤失敗，停止發文：{msg}") from None
            lines.append(f"- ⚠️ 登入或標籤檢查失敗：{msg}")
            bsky = None
    elif mode == "on":
        raise RuntimeError("找不到 BLUESKY_HANDLE／BLUESKY_APP_PASSWORD，請到 GitHub Secrets 設定")
    else:
        lines.append("- 登入：未提供 Secrets，略過")

    uri = url = ""
    status = "draft"
    if mode == "on":
        uri, url = bsky.post(post)
        status = "posted"
        lines.insert(1, f"- 貼文：{url}")
    state.setdefault("posted", []).insert(0, bluesky_record(e, post, mode, status, now, uri, url))
    state["posted"] = state["posted"][:KEEP_RECORDS]
    box.save({POSTED_FILE: state}, f"bluesky {status} {e['id']}")
    lines += [f"- 紀錄：{outbox_url(POSTED_FILE)}", "", "**貼文**", "```", post["text"], "```",
              "", "**連結卡**", f"- {post['embed']['external']['title']}",
              f"- {post['embed']['external']['description']}"]
    summary(lines)


# ==========================================
# 3. 電子報（Buttondown）
# ==========================================
def md_escape(s):
    return re.sub(r"([\\`*_\[\]<>])", r"\\\1", clean(s))


def day_editions(history, day):
    """當天能顯示的期別，早→晚排；同一時段重跑的只留最新一份。"""
    by_slot = {}
    for e in history:
        if usable(e) and str(e.get("date_str", "")).startswith(day):
            slot = e.get("period") or e["id"]
            if slot not in by_slot or str(e["id"]) > str(by_slot[slot]["id"]):
                by_slot[slot] = e
    return sorted(by_slot.values(), key=lambda x: str(x.get("date_str", "")))


def build_newsletter(editions, day):
    d = datetime.strptime(day, "%Y-%m-%d")
    date_text = f"{d.strftime('%b')} {d.day}, {d.year}"
    lead = editions[-1]
    more = len(editions) - 1
    subject = f"{d.strftime('%b')} {d.day}: {clean(lead['headline'])}"
    if more:
        subject += f" (+{more} more)"
    out = ["<!-- buttondown-editor-mode: plaintext -->",
           f"*Unblind News · {date_text}*", "",
           "How Taiwan's blue-leaning, green-leaning, third-force and public or commercial outlets "
           "covered today's biggest political "
           + ("story" if len(editions) == 1 else "stories") + ", and what each side left out.", ""]
    for i, e in enumerate(editions):
        if i:
            out += ["---", ""]
        out += [f"## {edition_name(e)}: {md_escape(e['headline'])}", "",
                f"**What all sides report.** {md_escape(e['what_all_sides_report'])}", ""]
        fr = sorted((f for f in (e.get("framing") or []) if isinstance(f, dict)
                     and f.get("summary") and f.get("camp") in CAMP_LABEL),
                    key=lambda f: CAMP_ORDER.index(f["camp"]))
        if fr:
            out += ["**How each camp framed it**", ""]
            out += [f"- {CAMP_LABEL[f['camp']]}: {md_escape(f['summary'])}" for f in fr]
            out.append("")
        for key, label in (("missed_if_blue_only", "Missed if you only read blue-leaning outlets"),
                           ("missed_if_green_only", "Missed if you only read green-leaning outlets")):
            if clean(e.get(key)):
                out += [f"**{label}.** {md_escape(e[key])}", ""]
        out += [f"[Read the full brief, with links to every source →]({en_url(e)})", ""]
    disclosure = clean(editions[0].get("ai_disclosure")) or "Compiled automatically with AI assistance."
    out += ["---", "", f"*{md_escape(disclosure)}* How we do it: [{METHOD_TEXT}]({METHOD_URL})", ""]
    return subject[:200], "\n".join(out)


def pick_newsletter(history, state, mode, now, day=None):
    """回傳 (day, editions, 既有紀錄 or None, 動作 'create'/'update'/None, 原因)。"""
    forced = bool(day)
    day = day or now.strftime("%Y-%m-%d")
    if not forced and now.hour < NEWSLETTER_FROM_HOUR:
        return day, [], None, None, f"台灣時間 {now:%H:%M}，{NEWSLETTER_FROM_HOUR}:00 以後才組當天的信"
    eds = day_editions(history, day)
    if not eds:
        return day, [], None, None, f"{day} 沒有能在 /en 顯示的期別，不建草稿"
    rec = next((r for r in state.get("emails", []) if r.get("date") == day), None)
    ids = [e["id"] for e in eds]
    if rec and rec.get("status") == "sent":
        return day, eds, rec, None, f"{day} 的信已經寄出"
    if mode == "preview" and rec and rec.get("status") == "draft":
        if rec.get("editions") == ids:
            return day, eds, rec, None, f"{day} 的草稿已經是最新（{len(ids)} 期）"
        return day, eds, rec, "update", f"更新 {day} 的草稿：{len(ids)} 期"
    if mode == "on" and rec and rec.get("status") == "draft" and rec.get("email_id"):
        return day, eds, rec, "update", f"把 {day} 的草稿更新成 {len(ids)} 期並寄出"
    return day, eds, rec, "create", f"{'寄出' if mode == 'on' else '建立草稿'}：{day}，{len(ids)} 期"


class Buttondown:
    def __init__(self, key):
        self.key = key

    def _call(self, method, path, extra_headers=None, **kw):
        headers = {"Authorization": f"Token {self.key}", "X-API-Version": BUTTONDOWN_VERSION}
        headers.update(extra_headers or {})
        try:
            r = requests.request(method, f"{BUTTONDOWN_API}{path}", headers=headers, timeout=30, **kw)
        except requests.RequestException as ex:
            raise RuntimeError(f"Buttondown {path} 連線失敗：{type(ex).__name__}") from None
        if r.status_code in (401, 403):
            raise RuntimeError(f"Buttondown {path}：金鑰沒有這個權限或無效（HTTP {r.status_code}）。"
                               "請使用者到 Buttondown 的 API 金鑰設定檢查權限：" + keep_secret_out(r.text[:200], self.key))
        if r.status_code >= 400:
            raise RuntimeError(f"Buttondown {path} 失敗（HTTP {r.status_code}）：" + keep_secret_out(r.text[:300], self.key))
        return r.json() if r.content else {}

    def subscriber_count(self):
        d = self._call("GET", "/subscribers", params={"type": "regular"})
        return int(d.get("count", len(d.get("results") or [])))

    def create(self, subject, body, send):
        data = {"subject": subject, "body": body, "status": "about_to_send" if send else "draft"}
        # 第一次用 API 寄出要加這個確認標頭（Buttondown 2026-04-01 版）；建草稿不用
        extra = {"X-Buttondown-Live-Dangerously": "true"} if send else None
        return self._call("POST", "/emails", extra_headers=extra, json=data)

    def update(self, email_id, subject, body, send):
        data = {"subject": subject, "body": body}
        if send:
            data["status"] = "about_to_send"
        return self._call("PATCH", f"/emails/{email_id}", json=data)


def record_subscribers(state, count, now, source):
    alert = count >= SUBSCRIBER_ALERT
    state.setdefault("subscribers", []).insert(0, {
        "at": now.strftime("%Y-%m-%d %H:%M"), "count": count, "source": source,
        "limit": FREE_PLAN_LIMIT, "alert_80": alert})
    state["subscribers"] = state["subscribers"][:KEEP_RECORDS]
    return alert


def run_newsletter(args):
    mode = mode_of("EN_NEWSLETTER")
    history = load_en()
    now = now_tw()
    day = None
    if "--date" in args:
        day = args[args.index("--date") + 1]
    if "--local" in args:
        day = day or next((str(e.get("date_str", ""))[:10] for e in history if usable(e)), now.strftime("%Y-%m-%d"))
        eds = day_editions(history, day)
        if not eds:
            sys.exit(f"{day} 沒有能在 /en 顯示的期別")
        subject, body = build_newsletter(eds, day)
        print("主旨：", subject, "\n\n" + body)
        return
    if mode == "off":
        print("EN_NEWSLETTER=off，不動")
        return

    box = Outbox()
    state = box.read(NEWSLETTER_FILE, {"emails": [], "subscribers": []})
    day, eds, rec, action, reason = pick_newsletter(history, state, mode, now, day)
    print(reason)
    if not action:
        summary(["### 電子報：略過", f"- {reason}"])
        return

    key = os.environ.get("BUTTONDOWN_API_KEY", "").strip()
    if not key:
        raise RuntimeError("找不到 BUTTONDOWN_API_KEY，請到 GitHub Secrets 設定")
    bd = Buttondown(key)
    subject, body = build_newsletter(eds, day)
    send = mode == "on"
    lines = [f"### 電子報：{'草稿（未寄出）' if not send else '寄出'}｜{reason}"]

    # 訂閱數（唯讀）：失敗不影響草稿
    try:
        count = bd.subscriber_count()
        alert = record_subscribers(state, count, now, "newsletter")
        lines.append(f"- 訂閱數：{count}／{FREE_PLAN_LIMIT}" + ("｜⚠️ 已達 80 人，請營運提醒使用者決定付費或暫停" if alert else ""))
    except Exception as ex:  # noqa: BLE001
        lines.append(f"- ⚠️ 讀不到訂閱數：{keep_secret_out(ex, key)}")

    if action == "update":
        d = bd.update(rec["email_id"], subject, body, send)
    else:
        d = bd.create(subject, body, send)
    email_id = d.get("id") or (rec or {}).get("email_id", "")
    new = {"date": day, "mode": mode, "status": "sent" if send else "draft", "email_id": email_id,
           "subject": subject, "editions": [e["id"] for e in eds],
           "at": now.strftime("%Y-%m-%d %H:%M"), "chars": len(body)}
    emails = [r for r in state.get("emails", []) if r.get("date") != day]
    state["emails"] = ([new] + emails)[:KEEP_RECORDS]
    box.save({NEWSLETTER_FILE: state}, f"newsletter {new['status']} {day}")
    lines += [f"- 主旨：{subject}", f"- 期別：{'、'.join(new['editions'])}",
              f"- 紀錄：{outbox_url(NEWSLETTER_FILE)}", "", "<details><summary>信件內容（Markdown）</summary>",
              "", "```", body, "```", "</details>"]
    summary(lines)


# ==========================================
# 4. 每週追蹤
# ==========================================
def bluesky_followers(handle):
    """公開的 getProfile，不用登入。"""
    r = requests.get(f"{BSKY_PUBLIC}/xrpc/app.bsky.actor.getProfile", params={"actor": handle}, timeout=30)
    r.raise_for_status()
    d = r.json()
    return int(d.get("followersCount", 0)), int(d.get("postsCount", 0))


def run_weekly(args):
    now = now_tw()
    row = {"at": now.strftime("%Y-%m-%d %H:%M"), "week_of": (now - timedelta(days=now.weekday())).strftime("%Y-%m-%d")}
    lines = ["### 英文版每週追蹤"]
    key = os.environ.get("BUTTONDOWN_API_KEY", "").strip()
    handle = os.environ.get("BLUESKY_HANDLE", "").strip()
    try:
        row["subscribers"] = Buttondown(key).subscriber_count() if key else None
    except Exception as ex:  # noqa: BLE001
        row["subscribers"] = None
        lines.append(f"- ⚠️ 讀不到訂閱數：{keep_secret_out(ex, key)}")
    try:
        row["bluesky_followers"], row["bluesky_posts"] = bluesky_followers(handle) if handle else (None, None)
    except Exception as ex:  # noqa: BLE001
        row["bluesky_followers"] = row["bluesky_posts"] = None
        lines.append(f"- ⚠️ 讀不到 Bluesky 追蹤者數：{type(ex).__name__}")
    row["alert_80"] = bool(row["subscribers"] is not None and row["subscribers"] >= SUBSCRIBER_ALERT)
    lines += [f"- 電子報訂閱數：{row['subscribers']}／{FREE_PLAN_LIMIT}"
              + ("｜⚠️ 已達 80 人，請營運提醒使用者決定付費或暫停" if row["alert_80"] else ""),
              f"- Bluesky 追蹤者：{row['bluesky_followers']}｜貼文數：{row['bluesky_posts']}"]
    if "--local" in args:
        print(json.dumps(row, ensure_ascii=False, indent=1))
        return
    box = Outbox()
    state = box.read(WEEKLY_FILE, {"weeks": []})
    state["weeks"] = ([row] + [w for w in state.get("weeks", []) if w.get("week_of") != row["week_of"]])[:KEEP_RECORDS]
    box.save({WEEKLY_FILE: state}, f"weekly {row['week_of']}")
    lines.append(f"- 紀錄：{outbox_url(WEEKLY_FILE)}")
    summary(lines)


def main():
    args = sys.argv[1:]
    cmd = args[0] if args else ""
    if cmd == "bluesky":
        run_bluesky(args)
    elif cmd == "newsletter":
        run_newsletter(args)
    elif cmd == "weekly":
        run_weekly(args)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
