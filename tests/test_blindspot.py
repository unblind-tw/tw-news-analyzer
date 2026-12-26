# -*- coding: utf-8 -*-
"""盲點對照（blindspot.py）：報告說某陣營看不到，但該陣營自己有報 → 抓出來、退回重寫、最後手段拿掉。
用法：python tests/run_tests.py；或 python tests/test_blindspot.py <程式資料夾> <資料資料夾>
"""
import json
import os
import sys

SRC, DATA = sys.argv[1], sys.argv[2]
os.environ.pop("GEMINI_API_KEY", None)
os.environ.pop("GITHUB_STEP_SUMMARY", None)
sys.path.insert(0, SRC)
import blindspot as bs  # noqa: E402
import fetch_and_analyze as fx  # noqa: E402

results = []


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(("✅" if cond else "❌"), name, detail)


def section(blue="本期兩邊報導重點相近，未見明顯資訊落差。", green="本期兩邊報導重點相近，未見明顯資訊落差。"):
    return (f"- **只看泛藍／泛白媒體的受眾盲點**：{blue}\n"
            f"- **只看泛綠媒體的受眾盲點**：{green}\n")


def art(source, title, snippet=""):
    return {"source": source, "title": title, "snippet": snippet}


def seen(sec, articles, excerpts=(), topic=""):
    return bs.find_seen(sec, bs.camp_texts(articles, excerpts, fx.camp_key_of), topic, fx.blindspot_plain_names())


# ---------- 真實案例（2026-12 稽核確認「同陣營其實有報」） ----------
CASES = [
    ("12/22 藍：udn 標題就寫了", dict(blue="本次收集到的泛藍與泛白媒體報導較少提及民進黨團已正式決議自推人選，且不放棄尋求與各黨派合作可能性的具體策略（見三立新聞報導）。"),
     art("udn", "國民黨基隆2議員退黨民進黨提前開會：不放棄尋求跟各黨派合作可能性")),
    ("12/22 綠：自由時報標題就寫了", dict(green="本次收集到的泛綠媒體報導較少深入提及國民黨「違反黨團決議一律開除黨籍」的具體黨紀處分細節（見聯合新聞網報導）。"),
     art("自由時報", "正副議長選舉憂掀骨牌效應 國民黨中央：違反黨團決議者開除黨籍")),
    ("12/24 藍：聯合新聞網標題就寫了", dict(blue="本次收集到的泛藍報導較少詳細提及陳亭妃率領13名議員公開表態、化解分裂危機的完整整合過程（見中央社報導）。"),
     art("聯合新聞網", "民進黨台南議長化解「分裂」危機 陳亭妃：心疼13名議員遭誤解")),
]
for name, kw, a in CASES:
    hits = seen(section(**kw), [a])
    check("抓得到 " + name, len(hits) == 1 and hits[0]["source"] == a["source"], str([h["shared"] for h in hits]))

LINE = CASES[0][1]["blue"]
TITLE = CASES[0][2]["title"]
check("同一標題出自泛綠或公媒 → 不算", not seen(section(blue=LINE), [art("自由時報", TITLE), art("中央社", TITLE)]))
check("只出現在導言也抓得到", len(seen(section(blue=LINE), [art("udn", "基隆議長選舉", "民進黨團說不放棄尋求與各黨派合作可能性。")])) == 1)
check("只出現在摘錄也抓得到", len(seen(section(blue=LINE), [], [
    {"source": "TVBS新聞網", "title": "基隆", "excerpt": "昨晚開會。民進黨團表示不放棄尋求與各黨派合作可能性。"}])) == 1)

# ---------- 不誤判 ----------
A = [art("自由時報", "國民黨拿「奶昔大哥」推廣入黨！周軒怒轟：麥當勞的法務在路上了")]
check("描述同陣營有報什麼的前半句不比對（未…）", not seen(section(
    green="泛綠媒體集中報導網路上「麥當勞法務在路上」的酸民反應，未深入探討該入黨活動的實際成效（見聯合新聞網報導）。"), A))
B = [art("聯合新聞網", "藍白合作！周榆修任新北副市長 喊出「聯合治理」")]
check("「多聚焦於…」子句不比對", not seen(section(
    blue="泛藍及白營報導多聚焦於周榆修任新北副市長的藍白合作，較少提及黃國昌得票數減少了2762票（見自由時報報導）。"), B))
check("前半句已經在說「較少」就照樣比對", len(seen(section(
    blue="泛藍報導較少提及周榆修任新北副市長喊出聯合治理，未說明得票數變化（見自由時報報導）。"), B)) == 1)
check("前半句講的是其他陣營報了什麼 → 照樣比對", len(seen(section(
    blue="綠營媒體報導周榆修任新北副市長喊出聯合治理，但泛藍報導多聚焦於人事（見自由時報報導）。"), B)) == 1)
common = [art("聯合新聞網", f"民眾黨台北市議長選舉第{i}則") for i in "甲乙丙丁戊己庚辛"]
check("很多報導都有的詞不算", not seen(section(blue="未提及民眾黨台北市議長選舉的內部協商（見自由時報報導）。"), common))
check("只有議題關鍵詞相同不算", not seen(section(blue="未提及死刑憲法法庭判決的法理依據（見自由時報報導）。"),
                             [art("聯合新聞網", "死刑憲法法庭判決 藍營批評")], topic="死刑憲法法庭判決"))
check("「未見明顯資訊落差」不會被抓", not seen(section(), [art("udn", "藍白媒體報導重點 兩邊大不同")]))
check("沒有資料、沒有盲點段都不出錯", bs.find_seen("", {}) == [] and bs.find_seen(section(blue=LINE), {}) == [])

check("只有案名相同（單一短片段）不算", not seen(section(blue="未詳細提及徐永明曾涉SOGO收賄案之一審判刑7年4月至二審改判無罪的審理脈絡（見自由時報報導）。"),
                                 [art("TVBS新聞", "曾捲SOGO收賄案退時力！徐永明合體黃國昌")], topic="徐永明 民眾黨"))
check("只有職稱加人名相同不算", not seen(section(blue="未提及民眾黨主席黃國昌過去簽署「暫停死刑公開信」（見自由時報報導）。"),
                               [art("聯合新聞網", "民眾黨主席黃國昌：支持藍白合作")]))
check("引號裡的「沒有」不算在說沒報", not seen(section(
    green="泛綠媒體雖點出國民黨「已沒有任何優勢」且藍白分裂，但較少深入探討國民黨內部的檢討方向（見中時新聞網報導）。"),
    [art("自由時報", "黃暐瀚：藍白分裂 國民黨已沒有任何優勢")]))
check("整句都在描述該陣營報了什麼 → 不比對", not seen(section(
    green="泛綠媒體詳細報導了民進黨成立緊急應變小組並盤點各縣市災情。然而，較少提及在野黨的質疑（見聯合新聞網報導）。"),
    [art("太報", "民進黨成立緊急應變小組 盤點各縣市災情")]))
check("描述句的新聞內容含「未提出」不算在說沒報", not seen(section(
    green="泛綠媒體集中報導國民黨未提出黨產清冊遭批，較少提及藍營主張的程序疑義（見聯合新聞網報導）。"),
    [art("自由時報", "國民黨未提出黨產清冊遭批")]))
check("「媒體報導較少提及」照樣比對", len(seen(section(
    blue="泛藍媒體報導較少提及民進黨不放棄尋求與各黨派合作可能性的策略（見三立新聞報導）。"), [CASES[0][2]])) == 1)
check("導言不同句的零散詞不湊在一起", not seen(section(blue="未提及內政部長劉世芳要求各縣市清查宮廟補助（見自由時報報導）。"),
                                 [art("聯合新聞網", "議會質詢", "內政部長今天出席活動。劉世芳致詞後離席。議員談到宮廟補助。")]))
check("沒報的內容含「強調」「聚焦」也照樣比對", len(seen(section(
    blue="未聚焦於民進黨強調不放棄尋求與各黨派合作可能性的策略（見三立新聞報導）。"), [CASES[0][2]])) == 1)
check("越多家報同一件事，照樣抓得到", len(seen(section(blue=LINE), [
    art(m, TITLE, TITLE) for m in ("udn", "中時新聞網", "TVBS新聞網", "聯合新聞網")])) == 1)
SUB = section().replace("本期兩邊報導重點相近，未見明顯資訊落差。", "\n  - " + LINE, 1)
sub_hits = seen(SUB, [CASES[0][2]])
check("AI 換行寫成次層清單也抓得到、拿得掉", len(sub_hits) == 1
      and bs.remove_seen(SUB, {h["sentence"] for h in sub_hits})[0] == section(blue=bs.REMOVED_TEXT), str(sub_hits)[:80])

# ---------- 拿掉 ----------
other = "未提及柯美蘭參選黨代表的初衷（見自由時報報導）。"
rep = "### 2. 盲點\n" + section(blue=LINE + other)
hit = seen(rep, [CASES[0][2]])
fixed, n = bs.remove_seen(rep, {h["sentence"] for h in hit})
check("只拿掉有問題的那句", n == 1 and "各黨派合作" not in fixed and other in fixed)
rep = section(blue=LINE)
fixed, n = bs.remove_seen(rep, {h["sentence"] for h in seen(rep, [CASES[0][2]])})
check("整行都拿掉 → 改成「未能確認」", n == 1 and fixed == section(blue=bs.REMOVED_TEXT))
rep = section(blue=LINE.replace("（見三立新聞報導）。", "。（見三立新聞報導）"))
fixed, n = bs.remove_seen(rep, {h["sentence"] for h in seen(rep, [CASES[0][2]])})
check("出處在句號後面也一起拿掉", n == 1 and "三立" not in fixed, fixed[:60])
check("沒有要拿掉的句子 → 一字不差", bs.remove_seen(rep, set()) == (rep, 0))

P1 = "民進黨翻出黃國昌過去簽署「暫停死刑公開信」的紀錄（見自由時報報導）"
P2 = "國民黨內部電話徵詢後25人反對讓出北市副議長給民眾黨的數據（見放言Fount Media報導）"
T2 = art("中時新聞網", "硬起來！藍營25人反對讓出北市副議長")
for name, body, want in (("後一點", f"{P1}，以及{P2}。", P1 + "。"), ("前一點", f"{P2}，以及{P1}。", P1 + "。")):
    rep = section(blue=body)
    fixed, n = bs.remove_seen(rep, {h["sentence"] for h in seen(rep, [T2])})
    check(f"一句寫兩點，只拿掉有問題的{name}", n == 1 and fixed == section(blue=want), fixed.split("\n")[0])
QUOTE = "較少提及民進黨說「不放棄尋求跟各黨派合作可能性。會繼續努力」的說法（見三立新聞報導）。"
rep = section(blue=QUOTE)
check("引號裡的句號不切，不留殘文", bs.remove_seen(rep, {h["sentence"] for h in seen(rep, [CASES[0][2]])})[0]
      == section(blue=bs.REMOVED_TEXT))

# ---------- 提示詞資料三 ----------
many = [art("自由時報", f"很長的標題{i}" + "字" * 50 + " - 自由時報") for i in range(30)] + [art("聯合新聞網", "藍營標題")]
t = bs.titles_by_camp(many, fx.camp_key_of, fx.CAMP_LABELS)
check("資料三列出全部標題、不截斷、照陣營分開", t.count("- [自由時報]") == 30 and "字" * 50 in t and "共 30 則" in t and "- [聯合新聞網] 藍營標題" in t)
check("資料三沒有資料時寫（無）", bs.titles_by_camp([], fx.camp_key_of, fx.CAMP_LABELS) == "（無）")

# ---------- 接到產生流程 ----------
texts = bs.camp_texts([CASES[0][2]], [], fx.camp_key_of)
full = "### 2. 盲點\n" + section(blue=LINE)
issues, _ = fx.run_consistency(full, "", "", texts, "")
mine = [i for i in issues if i["kind"] == "blindspot_seen"]
check("run_consistency 有跑盲點對照", len(mine) == 1)
check("不給陣營資料時照舊（舊呼叫方式相容）", not [i for i in fx.run_consistency(full, "", "")[0] if i["kind"] == "blindspot_seen"])
fb = fx.build_feedback([], mine)
check("退回訊息寫明哪一家報過", "盲點不成立" in fb and "udn" in fb and "未見明顯資訊落差" in fb)


def run_generate(outputs):
    """用假的 AI 回應跑 generate_report，看重寫和最後手段。回傳 (報告, 紀錄, 呼叫次數)。"""
    calls = []
    keep = (fx.call_gemini, fx.validate_report, fx.find_missing_markers)
    fx.call_gemini = lambda prompt, **k: (calls.append(prompt), outputs[min(len(calls), len(outputs)) - 1])[1]
    fx.validate_report = lambda r: ""
    fx.find_missing_markers = lambda r: []
    try:
        r, info = fx.generate_report("提示", "", "", texts, "")
    finally:
        fx.call_gemini, fx.validate_report, fx.find_missing_markers = keep
    return r, info, calls


r, info, calls = run_generate([full, "### 2. 盲點\n" + section()])
check("重寫後改好 → rewritten，不用拿掉", info["status"] == "rewritten" and "blindspot_removed" not in info and len(calls) == 2
      and "盲點不成立" in calls[1])
r, info, calls = run_generate([full])
check("重寫後仍矛盾 → 拿掉並留紀錄", info.get("blindspot_removed") == 1 and "各黨派合作" not in r and bs.REMOVED_TEXT in r
      and info["status"] == "rewritten", str(info))

cite_same = full.replace("見三立新聞報導", "見聯合新聞網報導")
r, info, calls = run_generate([cite_same])
check("拿掉後，同一點引起的出處問題也不留", info["status"] == "rewritten" and "issues" not in info, str(info))
keep_ai = fx.check_consistency_ai, fx.API_KEY
fx.check_consistency_ai = lambda *a: ([{"quote": "和報告差一個字的引述", "problem": "說話者矛盾", "source_says": "", "by": "ai", "kind": "quote"}], True)
fx.API_KEY = "測試用假值"
r, info, calls = run_generate([full])
fx.check_consistency_ai, fx.API_KEY = keep_ai
check("和盲點無關的引述問題要留著（flagged）", info["status"] == "flagged" and info.get("blindspot_removed") == 1
      and "差一個字" in str(info.get("issues")), str(info))
conflict = ("【多方對照事實摘要】：綠委說「這是殺人又誅心」。\n\n" + full.replace(
    "（見三立新聞報導）", "，藍委說「這是殺人又誅心」（見三立新聞報導）"))
check("（前提）同一句引述在摘要和盲點寫成不同陣營", bool(fx.find_quote_conflicts(conflict)))
r, info, calls = run_generate([conflict])
check("矛盾隨盲點消失後，不再刪摘要裡正確的句子", "綠委說「這是殺人又誅心」" in r and info["status"] == "rewritten"
      and info.get("blindspot_removed") == 1, str(info))
former = full.replace("較少提及民進黨團", "較少提及民眾黨主席柯文哲批評民進黨團")
r, info, calls = run_generate([former])
check("職稱修正後，同一點盲點照樣拿得掉", info.get("blindspot_removed") == 1 and "各黨派合作" not in r, str(info))
check("替代句通過必要欄位檢查", not [m for m in fx.find_missing_markers("### 2. x\n" + section(blue=bs.REMOVED_TEXT)) if "盲點" in m])

# ---------- 快照 ----------
history = json.load(open(os.path.join(DATA, "news_history.json"), encoding="utf-8"))
hits = [(e["id"], h) for e in history
        for h in seen(fx._report_section(e["report"], 2), e["sources"], topic=e["topic"])]
check("切成一點一點後接起來一字不差", all("".join(bs._split_points(e["report"])) == e["report"] for e in history))
check("快照 30 期跑得完，抓到的都有共同文字", all(sum(map(len, h["shared"])) >= bs.MIN_TOTAL for _, h in hits), f"抓到 {len(hits)} 句")

print(f"\n{sum(results)}/{len(results)} 通過")
sys.exit(0 if all(results) else 1)
