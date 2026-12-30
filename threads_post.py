#!/usr/bin/env python3
"""
政治解盲：每天晚報自動發到 Threads（脆）

流程（全部在 GitHub Actions 裡跑）：
  1. 讀 news_history.json 最新一期，確認是「今天的晚報」而且還沒發過
  2. 從報告抽出：事實摘要、只看泛藍／泛白的盲點、只看泛綠的盲點、缺失拼圖
  3. 組出貼文文字（Threads 上限 500 字元，emoji 以 UTF-8 位元組計）
  4. 用 Chrome 把 HTML 模板畫成 1080×1350 圖卡
  5. 圖卡推到 repo 的 threads-cards 分支，取得公開網址（Threads 會從網址下載圖片）
  6. 呼叫 Threads API：建立圖片容器 → 等處理完成 → 發佈 → 在底下回覆 LINE／官網連結
  7. 把已發的期別記在 threads-cards 分支的 posted.json，避免同一期重複發

開關（GitHub → Settings → Secrets and variables → Actions → Variables）：
  THREADS_AUTOPOST = off      完全不動（沒設定也等於 off）
  THREADS_AUTOPOST = preview  只在「手動執行」時產生文字和圖卡給你看，不呼叫 Threads
  THREADS_AUTOPOST = on       正式自動發文（只發當天晚報）

需要的 Secret：THREADS_ACCESS_TOKEN（Threads 長期權杖）

本機測試：python threads_post.py --local     （只印文字、產圖卡，不碰 git 和 Threads）
"""
import html
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

TW_TZ = timezone(timedelta(hours=8))
DATA_FILE = "news_history.json"
TEMPLATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "threads_card_template.html")
CARD_BRANCH = "threads-cards"
STATE_FILE = "posted.json"
GRAPH = "https://graph.threads.net/v1.0"

EXPECTED_USERNAME = os.environ.get("THREADS_USERNAME", "unblindnews")  # 防呆：權杖不是這個帳號就不發
LINE_URL = "https://lin.ee/PTTOEMY"
SITE_URL = "https://unblindnews.com"
THREADS_SITE_URL = SITE_URL + "/t"  # Threads 專用入口（內容同首頁），Cloudflare 路徑統計可分辨從 Threads 來的造訪（20261203）
# 主文結尾的提問，依日期輪替，避免每天同一句（20261203 改短版主文）
QUESTIONS = [
    "你平常比較常看哪一邊的報導？",
    "圖卡裡兩邊漏掉的，你覺得哪一個比較重要？",
    "圖卡裡的哪一點是你原本不知道的？",
    "你覺得還有哪個角度，兩邊都沒講？",
    "看完圖卡，跟你原本的印象一樣嗎？",
]

MODE = (os.environ.get("THREADS_AUTOPOST") or "off").strip().lower()
MAX_POST_WEIGHT = 470  # 官方上限 500，留一點緩衝
CARD_W, CARD_H = 1080, 1350
HEADLINE = {"早報": "今早解盲", "午報": "午間解盲", "晚報": "今晚解盲"}


# ==========================================
# 1. 從報告抽重點
# ==========================================
def text_weight(text):
    """Threads 的字數算法：一般字算 1，emoji 以 UTF-8 位元組數計算。"""
    total = 0
    for ch in text:
        cp = ord(ch)
        if cp >= 0x1F000 or 0x2600 <= cp <= 0x27BF or cp in (0xFE0F, 0x200D):
            total += len(ch.encode("utf-8"))
        else:
            total += 1
    return total


def clean_text(s):
    s = re.sub(r"\*\*", "", s or "")
    s = re.sub(r"\s*[（(]\s*見[^（()）]*[)）]", "", s)  # 拿掉「(見○○報導)」出處括號，貼文太長
    s = re.sub(r"第[一二三]句(?=具體|指出|補充|說明|[：:])(?:具體)?(?:指出|補充|說明)?[：:，,]?", "", s)  # 拿掉 AI 照抄的寫作指示字樣（12/2 晚報發生過）
    s = re.sub(r"\s+", " ", s).strip(" -・")
    return s.strip()


def first_sentences(s, max_sentences=2):
    parts = re.split(r"(?<=。)", s)
    return "".join(p for p in parts[:max_sentences] if p).strip()


def safe_cut(text, limit):
    """超過長度就在標點處截斷，而且不切在「」裡面。"""
    if text_weight(text) <= limit:
        return text
    depth, best, used = 0, -1, 0
    for i, ch in enumerate(text):
        used += text_weight(ch)
        if used > limit - 1:
            break
        if ch in "「『（(":
            depth += 1
        elif ch in "」』）)":
            depth = max(0, depth - 1)
        if depth == 0 and ch in "，、；：。":
            best = i
    if best >= 0 and best >= len(text[:i]) * 0.4:
        return text[:best].rstrip("，、；：。") + "…"
    cut = text[: max(1, i)]
    if cut.count("「") > cut.count("」"):
        cut = cut[: cut.rfind("「")]
    return cut.rstrip("，、；：") + "…"


def section(report, num):
    m = re.search(rf"###\s*{num}\.(.*?)(?=\n###\s*\d\.|\Z)", report, re.S)
    return m.group(1) if m else ""


def extract_fields(entry):
    """回傳 dict；任何一項抓不到就回傳 None（這期不發）。"""
    report = entry.get("report") or ""
    m = re.search(r"【多方對照事實摘要】\**\s*[：:]\s*\**\s*(.+)", report)
    if not m:  # 舊格式：標題下一段就是摘要
        m = re.search(r"###\s*🎯[^\n]*\n+([^\n#【|]+)", report)
    fact = clean_text(m.group(1)) if m else ""

    sec2, sec3 = section(report, 2), section(report, 3)
    mb = re.search(r"只看泛藍[^：:\n]*?[：:]\**\s*(.+)", sec2)
    mg = re.search(r"只看泛綠[^：:\n]*?[：:]\**\s*(.+)", sec2)
    # 20261204：AI 的標籤會變（例如「設施拼圖」「環節（缺失拼圖）」），只要該行有「拼圖」加冒號就算；12/3 晚報因此漏發
    mp = re.search(r"拼圖[^：:\n]*?[：:]\**\s*(.+)", sec3)
    fields = {
        "topic": (entry.get("topic") or "").strip(),
        "fact": first_sentences(fact, 2),
        "blue": first_sentences(clean_text(mb.group(1)), 1) if mb else "",
        "green": first_sentences(clean_text(mg.group(1)), 1) if mg else "",
        "gap": first_sentences(clean_text(mp.group(1)), 1) if mp else "",
        "count": entry.get("article_count") or "",
        "date": str(entry.get("date_str", ""))[:10].replace("-", "/"),
        "period": entry.get("period") or "晚報",
        "id": entry.get("id"),
    }
    if any(len(fields[k]) < 15 for k in ("fact", "blue", "green", "gap")) or not fields["topic"]:
        return None
    # 藍綠兩邊的盲點、或缺失拼圖因為沒有原文根據而不列（evidence.py 的說明文字）：主文會寫「還有一件事兩邊都沒講清楚」，沒內容就不發
    if "因此不列" in fields["gap"] or ("因此不列" in fields["blue"] and "因此不列" in fields["green"]):
        return None
    return fields


def topic_tag_of(topic):
    """Threads 一則貼文只能有一個話題標籤（1–50 字，不可含 . 和 &）。"""
    words = topic.split()
    tag = words[0] if words and len(words[0]) >= 2 and not words[0].isdigit() else "".join(words)
    tag = re.sub(r"[.&#]", "", tag)[:50]
    return tag or "政治解盲"


def ab_topic_tag(f, now=None):
    """主題標籤輪流測試（20261210 起約 2 週，使用者 12/10 同意）：
    報告日期（台北）是偶數日用廣主題「政治」，奇數日用當期議題（topic_tag_of）。
    回傳 (標籤, 組別)，組別 broad＝廣主題、topic＝當期議題；兩組都記進 posted.json，之後比較瀏覽數。"""
    m = re.search(r"/(\d{1,2})$", f.get("date", "")) if f.get("date") else None
    day = int(m.group(1)) if m else (now or datetime.now(TW_TZ)).day
    if day % 2 == 0:
        return "政治", "broad"
    return topic_tag_of(f["topic"]), "topic"


def posted_record(f, media_id, permalink, tag, group, card_url, now=None):
    """posted.json 的一筆紀錄（官網單期報告頁也讀這裡的 card_url 當 og:image）。"""
    return {
        "id": f["id"], "media_id": media_id, "permalink": permalink,
        "posted_at": (now or datetime.now(TW_TZ)).strftime("%Y-%m-%d %H:%M"),
        "topic_tag": tag, "tag_group": group, "card_url": card_url,
    }


def question_of(f):
    digits = re.sub(r"\D", "", f.get("id", "")) or "0"
    return QUESTIONS[int(digits[:8]) % len(QUESTIONS)]


def build_post_text(f):
    """短版主文（20261203 起）：開頭一句事實＋一個提問，藍綠盲點和缺失拼圖交給圖卡。"""
    limit = 90
    while True:
        text = "\n".join([
            f"🔍 {HEADLINE.get(f['period'], '今晚解盲')}｜{f['topic']}",
            "",
            safe_cut(first_sentences(f["fact"], 1), limit),
            "",
            f"只看藍營或只看綠營的媒體，各會漏掉什麼？還有一件事兩邊都沒講清楚 👉 我們比對 {f['count']} 篇原生報導，整理在圖卡。",
            "",
            question_of(f),
            "",
            f"（AI 自動整理，可能有誤；出處見官網{f['period']}）",
        ])
        if text_weight(text) <= MAX_POST_WEIGHT:
            return text
        limit -= 10
        if limit < 40:
            raise RuntimeError("貼文縮到最短仍超過字數上限")


def build_reply_text():
    return (f"🔗 想自己查其他新聞？免費加 LINE「隨手解盲」：{LINE_URL}\n"
            "丟關鍵字或新聞網址，就會列出藍綠白各自的盲點和報導出處。\n\n"
            f"📊 每天早中晚報完整分析、媒體分類清單 👉 {THREADS_SITE_URL}")


# ==========================================
# 2. 畫圖卡
# ==========================================
def render_card(f, out_path):
    from playwright.sync_api import sync_playwright

    with open(TEMPLATE_FILE, encoding="utf-8") as fp:
        tpl = fp.read()
    values = {
        "DATE": f["date"], "PERIOD": f["period"], "HEADLINE": HEADLINE.get(f["period"], "今晚解盲"),
        "TOPIC": f["topic"], "COUNT": str(f["count"]),
        "FACT": safe_cut(f["fact"], 140), "BLUE": safe_cut(f["blue"], 115),
        "GREEN": safe_cut(f["green"], 115), "GAP": safe_cut(f["gap"], 105),
    }
    for k, v in values.items():
        tpl = tpl.replace("{{" + k + "}}", html.escape(v))

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome")  # GitHub 的 Ubuntu 機器已內建 Chrome
        except Exception:
            browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": CARD_W, "height": CARD_H})
        page.set_content(tpl, wait_until="load")
        page.wait_for_timeout(300)
        for scale in (1.0, 0.94, 0.88, 0.82, 0.76, 0.70):
            page.evaluate(f"document.documentElement.style.setProperty('--s', '{scale}')")
            fits = page.evaluate("document.getElementById('wrap').scrollHeight <= document.body.clientHeight - 120")
            if fits:
                break
        else:
            browser.close()
            raise RuntimeError("圖卡內容太長，縮小字級後仍放不下")
        page.screenshot(path=out_path, clip={"x": 0, "y": 0, "width": CARD_W, "height": CARD_H})
        browser.close()
    return out_path


# ==========================================
# 3. 圖卡與發文紀錄放到 threads-cards 分支（不影響 main）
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


def load_state():
    r = subprocess.run(["git", "fetch", "--depth=1", "origin", CARD_BRANCH], capture_output=True)
    if r.returncode != 0:
        return {"posted": []}  # 分支還不存在：第一次執行
    try:
        return json.loads(git("show", f"FETCH_HEAD:{STATE_FILE}").decode("utf-8"))
    except Exception:
        return {"posted": []}


def push_branch(files, message):
    """用 git 底層指令建立只有這幾個檔案的新 commit，強制推到 threads-cards。
    分支永遠只有一個 commit，舊圖卡不會一直累積在 repo 裡。"""
    entries = []
    for name, data in files.items():
        sha = git("hash-object", "-w", "--stdin", data=data).decode().strip()
        entries.append(f"100644 blob {sha}\t{name}")
    tree = git("mktree", data=("\n".join(entries) + "\n").encode()).decode().strip()
    commit = git("commit-tree", tree, "-m", message).decode().strip()
    git("push", "--force", "origin", f"{commit}:refs/heads/{CARD_BRANCH}")
    return commit


def wait_public(url, timeout=90):
    end = time.time() + timeout
    while time.time() < end:
        try:
            r = requests.head(url, timeout=15)
            if r.status_code == 200:
                return True
        except requests.RequestException:
            pass
        time.sleep(5)
    raise RuntimeError(f"圖卡網址 {timeout} 秒內仍無法公開存取：{url}")


# ==========================================
# 4. Threads API
# ==========================================
def api(method, path, token, **params):
    params["access_token"] = token
    url = f"{GRAPH}/{path}"
    try:
        if method == "GET":
            r = requests.get(url, params=params, timeout=60)
        else:
            r = requests.post(url, data=params, timeout=60)
    except requests.RequestException as e:
        # 連線錯誤的原文含完整網址（裡面有權杖），只留錯誤種類
        raise RuntimeError(f"Threads API {method} {path.split('/')[-1]} 連線失敗：{type(e).__name__}") from None
    try:
        body = r.json()
    except ValueError:
        body = {"raw": r.text[:300]}
    if r.status_code >= 400 or "error" in body:
        err = body.get("error", {}) if isinstance(body, dict) else {}
        # 只印錯誤訊息，不印網址（網址裡有權杖）
        raise RuntimeError(f"Threads API {method} {path.split('/')[-1]} 失敗：HTTP {r.status_code}｜"
                           f"{err.get('message') or body}｜code {err.get('code')}")
    return body


def wait_container(cid, token, timeout=180):
    time.sleep(10)
    end = time.time() + timeout
    while time.time() < end:
        st = api("GET", cid, token, fields="status,error_message")
        if st.get("status") == "FINISHED":
            return
        if st.get("status") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Threads 處理內容失敗：{st.get('status')} {st.get('error_message')}")
        time.sleep(5)
    raise RuntimeError("Threads 處理內容逾時")


def publish(uid, token, **container_params):
    cid = api("POST", f"{uid}/threads", token, **container_params)["id"]
    wait_container(cid, token)
    return api("POST", f"{uid}/threads_publish", token, creation_id=cid)["id"]


# ==========================================
# 5. 主流程
# ==========================================
def load_latest():
    with open(DATA_FILE, encoding="utf-8") as fp:
        history = json.load(fp)
    return history[0] if history else None


def decide(entry, state):
    """回傳 (要不要做, 原因)"""
    if MODE not in ("preview", "on"):
        return False, f"THREADS_AUTOPOST={MODE}，不發文"
    if not entry:
        return False, "news_history.json 沒有資料"
    if MODE == "preview":
        if os.environ.get("GITHUB_EVENT_NAME", "workflow_dispatch") != "workflow_dispatch":
            return False, "preview 模式只在手動執行時產生預覽"
        return True, "preview：產生預覽，不發文"
    today = datetime.now(TW_TZ).strftime("%Y-%m-%d")
    if entry.get("period") != "晚報" or not str(entry.get("date_str", "")).startswith(today):
        return False, f"最新一期是 {entry.get('date_str')} {entry.get('period')}，不是今天的晚報"
    if any(p.get("id") == entry.get("id") for p in state.get("posted", [])):
        return False, f"{entry.get('id')} 已經發過"
    day = str(entry.get("id", ""))[:8]
    if any(str(p.get("id", ""))[:8] == day for p in state.get("posted", [])):
        return False, f"{day} 今天已經發過一篇晚報（手動重跑的報告不再重發）"
    return True, f"發文：{entry.get('id')} {entry.get('topic')}"


def summary(lines):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    text = "\n".join(lines) + "\n"
    if path:
        with open(path, "a", encoding="utf-8") as fp:
            fp.write(text)
    print(text)


def output(key, value):
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as fp:
            fp.write(f"{key}={value}\n")


def main():
    args = sys.argv[1:]
    entry = load_latest()

    if "--local" in args:  # 本機測試：只印文字、產圖卡
        f = extract_fields(entry)
        if not f:
            sys.exit("這期報告抽不到完整的四段重點")
        text = build_post_text(f)
        print(text, f"\n\n（字數 {text_weight(text)}／500）\n\n{build_reply_text()}")
        print("圖卡：", render_card(f, f"threads_card_{f['id']}.png"))
        return

    if MODE not in ("preview", "on"):  # 開關關著：不碰 git、不碰 Threads
        print(f"THREADS_AUTOPOST={MODE}，不發文")
        if "--check" in args:
            output("should_post", "false")
        return

    state = load_state()
    ok, reason = decide(entry, state)
    fields = extract_fields(entry) if ok else None
    if ok and not fields:
        ok, reason = False, f"{entry.get('id')} 報告抽不到完整的四段重點，這期不發"
    print(reason)

    if "--check" in args:
        output("should_post", "true" if ok else "false")
        if not ok:
            summary([f"### Threads：略過", f"- {reason}"])
        return
    if not ok:
        return

    post_text = build_post_text(fields)
    reply_text = build_reply_text()
    tag, tag_group = ab_topic_tag(fields)
    card_name = f"card_{fields['id']}.png"
    render_card(fields, card_name)
    with open(card_name, "rb") as fp:
        card_bytes = fp.read()

    repo = os.environ["GITHUB_REPOSITORY"]
    state_bytes = json.dumps(state, ensure_ascii=False, indent=1).encode("utf-8")
    commit = push_branch({card_name: card_bytes, STATE_FILE: state_bytes}, f"card {fields['id']}")
    image_url = f"https://raw.githubusercontent.com/{repo}/{commit}/{card_name}"
    wait_public(image_url)

    lines = [f"### Threads：{'預覽（未發文）' if MODE == 'preview' else '自動發文'}",
             f"- 期別：{fields['id']} {fields['topic']}｜話題標籤：{tag}（{'廣主題' if tag_group == 'broad' else '當期議題'}組，輪流測試）",
             f"- 圖卡：{image_url}",
             f"- 字數：{text_weight(post_text)}／500",
             "", "**主文**", "```", post_text, "```", "", "**回覆**", "```", reply_text, "```"]

    if MODE == "preview":
        token = os.environ.get("THREADS_ACCESS_TOKEN", "").strip()
        if token:  # 只讀檢查：權杖是哪個帳號、發文權限與今日額度（不發文）
            try:
                me = api("GET", "me", token, fields="id,username")
                lim = api("GET", f"{me['id']}/threads_publishing_limit", token, fields="quota_usage,config")
                d = (lim.get("data") or [{}])[0]
                total = (d.get("config") or {}).get("quota_total", "?")
                ok_acct = "✅" if me.get("username") == EXPECTED_USERNAME else "❌ 帳號不符"
                lines.insert(1, f"- 權杖檢查：{ok_acct} @{me.get('username')}｜發文權限正常，24 小時內已用 {d.get('quota_usage', '?')}／{total} 則")
            except Exception as e:
                lines.insert(1, f"- ⚠️ 權杖檢查失敗：{e}")
        else:
            lines.insert(1, "- 權杖檢查：未提供 THREADS_ACCESS_TOKEN，略過")
        summary(lines)
        return

    token = os.environ.get("THREADS_ACCESS_TOKEN", "").strip()
    if not token:
        raise RuntimeError("找不到 THREADS_ACCESS_TOKEN，請到 GitHub Secrets 設定")
    me = api("GET", "me", token, fields="id,username")
    if me.get("username") != EXPECTED_USERNAME:
        raise RuntimeError(f"權杖帳號是 @{me.get('username')}，不是 @{EXPECTED_USERNAME}，停止發文")
    uid = me["id"]

    media_id = publish(uid, token, media_type="IMAGE", image_url=image_url, text=post_text, topic_tag=tag)
    permalink = api("GET", media_id, token, fields="permalink").get("permalink", "")

    # 主文發成功就先記錄，避免回覆失敗時下次重發主文
    state.setdefault("posted", []).insert(0, posted_record(fields, media_id, permalink, tag, tag_group, image_url))
    state["posted"] = state["posted"][:60]
    push_branch({card_name: card_bytes,
                 STATE_FILE: json.dumps(state, ensure_ascii=False, indent=1).encode("utf-8")},
                f"posted {fields['id']}")

    try:
        publish(uid, token, media_type="TEXT", text=reply_text, reply_to_id=media_id)
        lines.append("- 回覆連結：已發")
    except Exception as e:  # 回覆失敗不影響主文
        lines.append(f"- ⚠️ 回覆連結失敗：{e}")
    lines.insert(1, f"- 貼文：{permalink}")
    summary(lines)


if __name__ == "__main__":
    main()
