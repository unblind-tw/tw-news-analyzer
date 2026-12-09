# -*- coding: utf-8 -*-
"""選題檢查測試（《中文報告瑕疵交接單20261207v3》第 1 項：選題把兩件不相干的事併成一期）。
用法：python tests/run_tests.py（會自動準備資料）；或 python tests/test_topic_check.py <程式資料夾> <資料資料夾>

不呼叫 Gemini：call_gemini 換成假的，照順序回傳設定好的結果。
一、用快照 30 期存下來的來源標題當標題池，看哪幾期會被要求重選；
二、重選流程：重選成功、重選後還是兩件事、重選失敗、只有一個關鍵字、提示詞沒變。
"""
import json
import os
import sys

SRC = sys.argv[1]
DATA = sys.argv[2]
os.environ.pop("GEMINI_API_KEY", None)
os.environ.pop("GITHUB_STEP_SUMMARY", None)
sys.path.insert(0, SRC)
import fetch_and_analyze as fx  # noqa: E402

results = []


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(("✅" if cond else "❌"), name, detail)


print("=== 一、快照 30 期（用存下來的來源標題當標題池） ===")
history = json.load(open(os.path.join(DATA, "news_history.json"), encoding="utf-8"))
flagged = {}
for e in history:
    pool = [{"title": a.get("title", ""), "source": a.get("source", "")} for a in e.get("sources", [])]
    both = fx.topic_cooccur_titles(e["topic"], pool)
    if both == []:
        flagged[e["id"]] = e["topic"]
# 交接單的 3 期，加上 12/8 晚報「核能 政策」（標題多寫「核電」，還抓進香港的「查冊政策」）
WANT = {"20261207_1145": "蔣萬安 曠世智能", "20261206_1145": "林廷翰 普發2萬",
        "20261207_0745": "核廢 國民黨", "20261208_1845": "核能 政策"}
check("會被要求重選的剛好是這 4 期", flagged == WANT, json.dumps(flagged, ensure_ascii=False))
single = [e["id"] for e in history if fx.topic_cooccur_titles(e["topic"], []) is None]
check("單一關鍵字的 6 期不用檢查", len(single) == 6, str(single))

print("\n=== 二、重選流程（假的 AI） ===")
POOL = [
    {"source": "聯合新聞網", "title": "蔣萬安拜會秦慧珠 談市政合作 - 聯合新聞網"},
    {"source": "自由時報", "title": "民眾黨要求調查曠世智能案 議員質詢北市府 - 自由時報"},
    {"source": "中時新聞網", "title": "曠世智能案 民眾黨提調查 北市府回應 - 中時新聞網"},
    {"source": "三立新聞", "title": "立委補選 國民黨徵召名單出爐 - 三立新聞"},
]


class FakeAI:
    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts = []

    def __call__(self, prompt, **kw):
        self.prompts.append(prompt)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def run(replies, pool=POOL):
    fx.FETCH_STATS.clear()
    ai = FakeAI(replies)
    fx.call_gemini = ai
    topic = fx.select_topic(pool, "立委補選")
    return topic, ai, dict(fx.FETCH_STATS.get("topic_check") or {})


t, ai, c = run(["曠世智能 調查"])
check("同一則標題有兩個詞 → 不重選（呼叫 1 次）", t == "曠世智能 調查" and len(ai.prompts) == 1 and c == {"both": 2}, f"{t} {c}")

t, ai, c = run(["蔣萬安 曠世智能", "曠世智能 民眾黨"])
check("兩件事 → 重選成功（呼叫 2 次）", t == "曠世智能 民眾黨" and len(ai.prompts) == 2 and c.get("result") == "repick", f"{t} {c}")
check("重選的提示詞附上原因和上一次的關鍵字", "【重選】" in ai.prompts[1] and "「蔣萬安 曠世智能」" in ai.prompts[1]
      and ai.prompts[1].startswith(ai.prompts[0]))
check("檢查紀錄寫進 fetch_stats", c.get("first") == "蔣萬安 曠世智能" and c.get("both") == 0 and c.get("final") == t, str(c))

t, ai, c = run(["蔣萬安 曠世智能", "蔣萬安 立委補選"])
check("重選後還是兩件事 → 只用重選結果的第一個關鍵字", t == "蔣萬安" and c.get("result") == "first_word", f"{t} {c}")

t, ai, c = run(["蔣萬安 曠世智能", "曠世智能"])
check("重選回傳一個關鍵字 → 直接採用", t == "曠世智能" and c.get("result") == "repick", f"{t} {c}")

t, ai, c = run(["蔣萬安 曠世智能", fx.GeminiError("503")])
check("重選失敗 → 用第一次的第一個關鍵字，不中斷", t == "蔣萬安" and c.get("result") == "first_word" and "error" in c, f"{t} {c}")

t, ai, c = run(["蔣萬安 曠世智能", "「」"])
check("重選回傳空白 → 用第一次的第一個關鍵字", t == "蔣萬安" and c.get("result") == "first_word", f"{t} {c}")

t, ai, c = run(["立委補選"])
check("只有一個關鍵字 → 不檢查（呼叫 1 次）", t == "立委補選" and len(ai.prompts) == 1 and c == {}, f"{t} {c}")

t, ai, c = run(["「」", "曠世智能 調查"])
check("第一次回傳空白 → 照舊重問一次", t == "曠世智能 調查" and len(ai.prompts) == 2, f"{t} {c}")

t, ai, c = run(["蔣萬安 曠世智能"], pool=[])
check("標題池是空的 → 不檢查、不留紀錄", t == "蔣萬安 曠世智能" and len(ai.prompts) == 1 and c == {}, f"{t} {c}")

p = run(["立委補選"])[1].prompts[0]
check("第一次選題的提示詞沒變（規則 1～4、近期議題）", "請依照以下規則選出本期要分析的單一新聞事件" in p
      and "【關鍵字長度嚴格限制】" in p and "【立委補選】" in p and "- [三立新聞] 立委補選 國民黨徵召名單出爐 - 三立新聞" in p)

ok = all(results)
print(f"\n=== 結果：{sum(results)}/{len(results)} 通過 ===")
sys.exit(0 if ok else 1)
