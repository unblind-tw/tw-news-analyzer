# -*- coding: utf-8 -*-
"""出處核對（cite_check.py）離線測試：AI 換成假的。案例來自 2027-01-02 查證過的出處錯誤。
用法：python tests/run_tests.py；或 python tests/test_cite_check.py <程式資料夾> <資料資料夾>"""
import json
import os
import re
import sys

SRC = sys.argv[1]
DATA = sys.argv[2]
os.environ.pop("GEMINI_API_KEY", None)
os.environ.pop("GITHUB_STEP_SUMMARY", None)
sys.path.insert(0, SRC)
import cite_check as cc  # noqa: E402
import evidence as ev  # noqa: E402
import fetch_and_analyze as fx  # noqa: E402

results = []


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(("✅" if cond else "❌"), name, detail if not cond else "")


ARTS = [
    {"source": "中央廣播電臺", "title": "美軍空襲古巴 - 中央廣播電臺", "snippet": "古巴駐聯合國外交代表團已要求聯合國安全理事會召開緊急會議。"},
    {"source": "上報", "title": "中俄同聲譴責美軍空襲古巴 - 上報", "snippet": ""},
    {"source": "自由電子報3C科技", "title": "數發部MyData遭駭！3步驟查有沒有你 - 自由電子報3C科技", "snippet": "駭客疑似利用AI工具，繞過MyData的身分驗證機制。"},
    {"source": "鏡報", "title": "MyData爆個資疑遭外洩 民進黨團批：數發部該打屁股 - 鏡報", "snippet": ""},
    {"source": "Newtalk新聞", "title": "MyData疑遭入侵 明日開放查詢 - Newtalk新聞", "snippet": "數發部預計明日上午10時起開放民眾查詢自身資料是否受到影響。"},
    {"source": "自由時報", "title": "李四川：新北藍白合不會改變 - 自由時報", "snippet": "新北市長李四川表示，新北所有的藍白合在選前、選舉中間跟選後都不會改變。"},
]
HEAD = "### 1. 光譜\n- **🔍 同一事實，兩邊怎麼切？（敘事框架對照）**："
BLIND = "### 2. 盲點\n- **只看泛藍／泛白媒體的受眾盲點**："
GREEN = "### 2. 盲點\n- **只看泛綠媒體的受眾盲點**："


def claim(text, by, a="", quote="", same=True):
    return {"claim": text, "by": by, "a": a, "quote": quote, "same": same}


def run(report, *answers, arts=ARTS, **kw):
    """answers：每次問 AI 依序回傳的內容（清單＝每一句的 claims；字串＝改寫）。"""
    seq, prompts = list(answers), []

    def ask(prompt):
        prompts.append(prompt)
        x = seq.pop(0)
        if isinstance(x, Exception):
            raise x
        ids = re.findall(r"^(C[\d-]+)｜", prompt, re.M)
        if isinstance(x, str):
            return json.dumps({"units": [{"id": ids[0], "fix": x, "evidence": []}]})
        return json.dumps({"units": [{"id": i, "claims": c} for i, c in zip(ids, x)]})
    new, info = cc.enforce(report, arts, [], ask, fx.same_outlet, fx.camp_key_of, **kw)
    return new, info, prompts


print("=== 一、查證過的錯誤 ===")
Q1 = "古巴駐聯合國外交代表團已要求聯合國安全理事會召開緊急會議"
R1 = BLIND + "泛藍媒體較少提到古巴要求安理會召開緊急會議，以及中俄同聲譴責（見中央廣播電臺報導）。"
bad1 = [claim("古巴要求安理會開會", "中央廣播電臺", "A1", Q1), claim("中俄同聲譴責", "中央廣播電臺", "A2", "中俄同聲譴責美軍空襲古巴")]
new, info, p = run(R1, [bad1], [bad1], "")
check("央廣沒寫中俄譴責：改不了就刪", "中俄" not in new and ev.NOTE_BLIND in new and "上報才有" in info["removed"][0]["why"], (new, info))
new, info, p = run(R1, [bad1], [bad1], "泛藍媒體較少提到古巴要求安理會召開緊急會議（見中央廣播電臺報導）。", [bad1[:1]])
check("改寫後對得上就留下刪短的", new.endswith("較少提到古巴要求安理會召開緊急會議（見中央廣播電臺報導）。") and len(info["cut"]) == 1 and len(p) == 4, (new, info))
new, info, p = run(R1, [bad1], [bad1], "泛藍媒體較少提到古巴要求安理會召開緊急會議（見中央廣播電臺報導）。", [[claim("x", "中央廣播電臺")]])
check("改寫後仍對不上就刪", "安理會" not in new, new)
new, info, p = run(R1, [[claim("安理會已開會", "中央廣播電臺", "A1", Q1, same=False)]], "")
check("「要求開會」寫成「已開會」不算對得上", "安理會" not in new, new)

R2 = HEAD + "《Newtalk新聞》提到數發部開放查詢，並說明駭客利用AI工具繞過驗證。"
new, info, p = run(R2, [[claim("開放查詢", "Newtalk新聞", "A5", "數發部預計明日上午10時起開放民眾查詢"), claim("駭客用AI", "Newtalk新聞", "A3", "駭客疑似利用AI工具，繞過MyData的身分驗證機制")]], RuntimeError("x"), "")
check("正文直接寫媒體名稱、沒有括號也查", "AI工具" not in new and info["units"] == 1, (new, info))

R3 = "**【多方對照事實摘要】**：民進黨團批評數發部「該打屁股」，認為通報太慢（見自由電子報3C科技報導）。"
ok3 = [claim("該打屁股", "自由電子報3C科技", "A4", "民進黨團批：數發部該打屁股")]
new, info, p = run(R3, [ok3], [ok3])
check("摘要引錯媒體、別家真的有寫：改成那一家", "（見鏡報報導）" in new and info["recited"] and len(p) == 2, (new, info))
cheat = [claim("批評數發部", "自由電子報3C科技", "A3", "駭客疑似利用AI工具，繞過MyData的身分驗證機制")]
new, info, p = run(R3, [cheat], "")
check("AI 說對得上，但引號原話只在別家：仍擋", "打屁股」，認為" not in new, (new, info))

right = [claim("要求開會", "中央廣播電臺", "A1", Q1)]
new, info, p = run(BLIND + "泛藍媒體較少提到古巴要求安理會召開緊急會議（見中央廣播電臺報導）。", [[bad1[1]]], [right])
check("AI 第一次抄了別家、再問後被引的那家有寫：留著", "緊急會議（見中央廣播電臺報導）" in new and not info["removed"] and len(p) == 2, (new, info))

print("=== 二、對得上的不動 ===")
R5 = GREEN + "泛綠媒體較少提到新北藍白合不會改變（見自由時報、鏡報報導）。"
good5 = [claim("不會改變", "自由時報", "A6", "新北所有的藍白合在選前、選舉中間跟選後都不會改變")]
new, info, p = run(R5, [good5 + [claim("不會改變", "鏡報")]])
check("兩家只有一家有寫：出處只留那一家", "（見自由時報報導）" in new and not info["removed"] and len(p) == 1, new)
R6 = GREEN + "泛綠媒體較少提到新北藍白合不會改變（見鏡報報導）。"
new, info, p = run(R6, [good5], [good5], "")
check("盲點不能改引同陣營的媒體（自由時報是泛綠）", "自由時報" not in new and info["removed"], new)
plain_report = "**【多方對照事實摘要】**：數發部開放查詢。\n\n- **🧭 風向總評**：《上報》主導。"
new, info, p = run(plain_report)
check("沒有引媒體的句子不問 AI、一字不改", new == plain_report and not p and info["units"] == 0)

new, info, p = run("- 本次上榜媒體：自由時報、鏡報、上報")
check("只列媒體名稱的那一行不查", not p and info["units"] == 0)
two = [claim("不會改變", "自由時報", "A6", "新北所有的藍白合在選前、選舉中間跟選後都不會改變"), claim("不會改變", "鏡報", same=False)]
new, info, p = run(R5, [two])
check("括號列兩家、AI 每家各列一筆：有一家寫就留，只留那一家", "（見自由時報報導）" in new and not info["removed"], (new, info))
R8 = HEAD + "《自由時報》與《鏡報》都提到新北藍白合不會改變。"
new, info, p = run(R8, [two], "")
check("正文說兩家都有寫：兩家都要對得上", "鏡報" not in new and info["removed"], (new, info))
check("形容寫法的不查，有內容的照查", cc._is_style("聯合新聞網偏重財務投資角度") and cc._is_style("平實記錄各方說法")
      and not cc._is_style("鏡報客觀報導總統已簽署法案") and not cc._is_style("國民黨戰略需求是棄保")
      and not cc._is_style("關注其政治經驗不足的挑戰") and not cc._is_style("平實報導「該打屁股」") and not cc._is_style("安理會召開緊急會議"))
R7 = HEAD + "自由時報寫到新北藍白合不會改變，並引發在野黨批評（見自由時報報導）。"
bad7 = [claim("不會改變", "自由時報", "A6", "新北所有的藍白合在選前、選舉中間跟選後都不會改變"), claim("在野黨批評", "自由時報")]
new, info, p = run(R7, [bad7], "自由時報寫到新北藍白合不會改變（見自由時報報導）。", [bad7[:1]])
check("「引發批評」整個小句沒根據：可以刪掉那一段", new.endswith("自由時報寫到新北藍白合不會改變（見自由時報報導）。"), (new, info))
new, info, p = run(R7, [bad7], "（見自由時報報導）。")
check("刪到只剩出處括號：整句拿掉", "（見自由時報報導）" not in new, new)

print("=== 三、職稱、不在清單的媒體、數字 ===")
new, info, p = run("**【多方對照事實摘要】**：新北市副市長李四川表示藍白合不會改變，議會也會繼續合作。")
check("職稱照報導改正", "新北市市長李四川" in new and info["titles"], (new, info))
new, info, p = run(HEAD + "數發部通知300人。")
check("本期資料沒有的數字：那句拿掉", "300人" not in new and info["removed"], (new, info))

for name, text in (("剛接任的人", "**【多方對照事實摘要】**：新任主委李四川今天上任，各界關注後續人事安排。"),
                   ("前副市長", "**【多方對照事實摘要】**：前新北市副市長李四川今天出席活動，各界關注後續動向。"),
                   ("不同類職稱", "**【多方對照事實摘要】**：法務部次長李四川今天出席活動，各界關注後續動向。")):
    new, info, p = run(text)
    check(f"職稱不亂改：{name}", new == text, new)

print("=== 三之二、獨立審查找到的情況 ===")
N6 = "新北所有的藍白合在選前、選舉中間跟選後都不會改變"
T = BLIND + "泛藍媒體如上報較少提到新北藍白合不會改變（見自由時報報導）。"
new, info, p = run(T, [[claim("不會改變", "自由時報", "A6", N6)]])
check("點名「沒報的那家」不用有寫", new == T, (new, info))
new, info, p = run(HEAD + "自由時報寫到新北藍白合不會改變（見自由時報報導）。", [[]], [[]])
check("AI 兩次都沒回答某一句：丟例外或留紀錄，不當成對不上", False) if "removed" in info and info["removed"] else check("AI 沒回答的句子照原樣留著", info.get("unchecked") and "不會改變" in new, info)
S = "**【多方對照事實摘要】**：國民黨團痛批，新北藍白合不會改變，並引發民眾恐慌（見自由時報報導）。"
b = [claim("不會改變", "自由時報", "A6", N6), claim("民眾恐慌", "自由時報")]
new, info, p = run(S, [b], "新北藍白合不會改變（見自由時報報導）。", [b[:1]])
check("不可以刪掉「誰說的」讓指控變成事實", "不會改變" not in new and info["removed"], (new, info))
two = HEAD + "數發部該打屁股（見自由時報報導），新北藍白合不會改變（見鏡報報導）。"
x1, x2 = [claim("該打屁股", "鏡報", "A4", "民進黨團批：數發部該打屁股")], [claim("不會改變", "自由時報", "A6", N6)]
new, info, p = run(two, [x1, x2], [x1, x2], "")
check("一句兩個出處互相引錯：擋", info["removed"] and "打屁股" not in new, (new, info))
ok2 = HEAD + "數發部該打屁股（見鏡報報導），新北藍白合不會改變（見自由時報報導）。"
new, info, p = run(ok2, [x1, x2])
check("一句兩個出處都對：一字不差", new == ok2, (new, info))
new, info, p = run(HEAD + "自由時報強調新北藍白合不會改變（見鏡報報導）。", [x2], "")
check("正文點名的有寫、括號那家沒寫：擋", info["removed"], (new, info))
for text in ("民眾可在網路上報名參加", "代表向上報告進度", "公視預算遭刪減", "中央社會福利支出增加"):
    check(f"不是在引媒體：{text}", not cc._names_in(text, ["上報", "公視", "中央社"], fx.same_outlet), text)
check("媒體簡稱也認得", cc._names_in("如TVBS引述藍營說法，而台視則聚焦民生", ["TVBS新聞", "台視新聞網"], fx.same_outlet) == ["TVBS", "台視"])
wire = ARTS + [{"source": "中央社", "title": "行政院通過總預算案送立法院審議 - 中央社", "snippet": ""}, {"source": "民視新聞網", "title": "行政院通過總預算案送立法院審議 - 民視新聞網", "snippet": ""}]
W = BLIND + "泛藍媒體較少提到行政院通過總預算案（見民視新聞網報導）。"
new, info, p = run(W, [[claim("通過總預算", "民視新聞網", "A7", "行政院通過總預算案送立法院審議")]], arts=wire)
check("兩家登同一則稿、AI 填另一家的編號：算對得上", new == W and len(p) == 1, (new, info))

print("=== 三之三、第二輪審查找到的情況 ===")
check("刪掉誰說的、只剩指控：不行", not cc._speech_kept("數發部隱匿資安漏洞。", "民進黨團批評數發部隱匿資安漏洞，引發民眾恐慌。")
      and cc._speech_kept("民進黨團批評數發部隱匿資安漏洞。", "民進黨團批評數發部隱匿資安漏洞，引發民眾恐慌。"))
ST = [{"source": "上報", "title": "黃大明要求道歉並徹查全案 - 上報", "snippet": ""}, {"source": "中央社", "title": "行政院記者會 - 中央社", "snippet": ""}]
for who, good in (("李小華", False), ("黃大明", True)):
    text = f"**【當事人表態對照】**：\n- 🟦 {who}：要求道歉並徹查全案，並公布名單（見中央社報導）。"
    c = [claim("要求道歉並徹查", "中央社", "A1", "黃大明要求道歉並徹查全案")]
    new, info, p = run(text, [c], [c], "", arts=ST)
    check(f"表態改引別家：那家要有這位當事人（{who}）", ("見上報報導" in new) == good and f"{who}說：" in p[0], (new, info))
two = HEAD + "自由時報偏重地方人選角度，鏡報則提到民進黨團批評數發部（見鏡報報導）。"
c = [claim("民進黨團批評數發部", "鏡報", "A4", "民進黨團批：數發部該打屁股")]
new, info, p = run(two, [c], [c])
check("其中一家只有形容寫法：不刪，記成沒查到", new == two and info.get("unchecked"), (new, info))
text = "**【多方對照事實摘要】**：副市長李四川今天出席活動，各界關注後續動向。"
for title, want in (("李四川市長參選人登記", text), ("市長李四川出席", text.replace("副市長", "市長"))):
    new, info, p = run(text, arts=[{"source": "中央社", "title": title + " - 中央社", "snippet": ""}])
    check(f"職稱只認緊接在名字前面的：{title}", new == want, new)
text = HEAD + "行政院已撥款（見報導者），新北藍白合不會改變（見自由時報報導）。"
new, info, p = run(text, [[claim("不會改變", "自由時報", "A6", N6)]])
check("第一個括號認不出媒體：前半句不會消失", new == text, new)
TB = "### 1. 光譜\n| 立場分類 | 上榜媒體 | 主打敘事框架 | 結論 |\n|---|---|---|---|\n| 🟩 泛綠 | 自由時報 | 聚焦布局，如自由時報報導林家興退選。 | 支持綠營 |"
c = [claim("林家興退選", "自由時報")]
new, info, p = run(TB, [c], [c], "")
check("表格框架欄直接寫媒體名稱也查", info["units"] == 1 and "林家興" not in new and "支持綠營" in new, (new, info))
pnn = ["公視新聞網 PNN", "中央社 CNA", "TVBS新聞", "Rti 中央廣播電臺"]
check("來源名稱帶英文也認得", len(cc._names_in("公視新聞網指出甲事，中央社報導乙事，TVBS新聞網提到丙事，中央廣播電臺指出丁事", pnn, fx.same_outlet)) == 4)
check("報導內容有「未」「沒有」不算沒報", len(cc._names_in("自由時報指出未來三年預算倍增，上報報導藍營沒有提出配套", ["自由時報", "上報"], fx.same_outlet)) == 2
      and not cc._names_in("泛藍媒體如上報、中央社則較少提到", ["上報", "中央社"], fx.same_outlet))
def odd(prompt):
    return json.dumps({"units": [{"id": f"X{i}", "claims": [claim("x", "")]} for i in range(9)]})
try:
    cc.enforce(BLIND + "泛藍媒體較少提到新北藍白合（見自由時報報導）。", ARTS, [], odd, same_outlet=fx.same_outlet)
    check("AI 編號對不上：算沒完成", False)
except ValueError:
    check("AI 編號對不上：算沒完成", True)
text = "### 3. 缺口\n- **缺失拼圖**：自由時報報導數發部該打屁股（見自由時報報導）。後續程序仍待說明。"
c = [claim("該打屁股", "自由時報")]
new, info, p = run(text, [c], [c], "")
check("欄位刪到太短：只換那一欄的說明", "打屁股" not in new and "因此不列" in new, (new, info))
text = "**【多方對照事實摘要】**：新北藍白合在選前選後都不會改變（見自由時報、上報報導）。"
new, info, p = run(text, [[claim("不會改變", "自由時報", "A6", N6)]])
check("AI 沒查到的那家出處不刪", new == text, (new, info))

print("=== 三之四、第三輪審查找到的情況 ===")
text = BLIND + "泛藍媒體多聚焦數發部「該打屁股」，較少提到新北藍白合不會改變（見自由時報報導）。"
c = [claim("數發部該打屁股", "自由時報", "A4", "民進黨團批：數發部該打屁股"), claim("新北藍白合不會改變", "自由時報", "A6", N6)]
new, info, p = run(text, [c])
check("盲點「多聚焦甲、較少提到乙（見○○）」：甲事別家寫就算", new == text and len(p) == 1, (new, info))
c2 = [c[0], claim("新北藍白合不會改變", "自由時報")]
new, info, p = run(text, [c2], [c2], "較少提到新北藍白合不會改變（見自由時報報導）。")
check("乙事沒寫仍擋、不留沒有主詞的半句", "較少提到新北" not in new and info["removed"], (new, info))
S2 = ["三立新聞網", "聯合新聞網", "中央社", "公視新聞網", "中時新聞網", "民視新聞網"]
for t, n in (("泛綠的三立新聞網聚焦於甲事", 1), ("綠媒如三立新聞額外強調甲事", 1), ("而中央社（公媒）則平實引述甲事", 1), ("泛綠傾向的三立新聞與民視多強調甲事", 2),
             ("如聯合報強調甲事", 1), ("公視的預算遭到凍結", 0), ("公視等機構預算遭凍結", 0), ("公視與文化部協商", 0), ("中國時報指出甲事", 1)):
    check(f"點名媒體的寫法：{t}", len(cc._names_in(t, S2, fx.same_outlet)) == n, cc._names_in(t, S2, fx.same_outlet))
new, info, p = run(W.replace("民視新聞網", "中央社、民視新聞網"), [[claim("通過總預算", o, "A7", "行政院通過總預算案送立法院審議") for o in ("中央社", "民視新聞網")]], arts=wire)
check("兩家登同一則稿、都有引：兩家都留", "中央社、民視新聞網" in new, (new, info))

print("=== 三之五、第四輪審查找到的情況 ===")
S3 = ["聯合新聞網", "FTNN新聞網", "華視新聞網", "中央廣播電臺"]
check("括號並列兩家都認得", len(cc._names_in("商業媒體（如聯合新聞網、FTNN新聞網）切入點在於甲事", S3, fx.same_outlet)) == 2)
check("「同步記錄」也認得", len(cc._names_in("如華視新聞網指出甲事，中央廣播電臺同步記錄乙事", S3, fx.same_outlet)) == 2)
text = HEAD + "自由時報指出新北藍白合不會改變，鏡報一貫以來對此著墨，認為數發部該打屁股（見自由時報報導）。"
new, info, p = run(text, [[c2[0], claim("新北藍白合不會改變", "自由時報", "A6", N6)]])
check("另一家的寫法認不出來、但真的有寫：不刪", new == text, (new, info))
text = HEAD + "泛綠媒體如自由時報報導新北藍白合不會改變（見自由時報、鏡報報導）。"
new, info, p = run(text, [[claim("不會改變", "自由時報", "A6", N6), claim("不會改變", "鏡報")]])
check("只有括號多列的那家沒寫：只拿掉那家", "（見自由時報報導）" in new and not info["removed"], (new, info))
LI = [{"source": "中央社", "title": "新北市長李四川表示將推動政策 - 中央社", "snippet": "參觀人次達15,379人創單日新高"}]
for t in ("台北市副市長李四川今天出席活動，各界關注後續動向。", "蔣萬安與當年的副市長李四川共同推動公車月票，各界關注。"):
    t = "**【多方對照事實摘要】**：" + t
    new, info, p = run(t, arts=LI)
    check("別的縣市、以前的職稱不改", new == t, new)
t = "**【多方對照事實摘要】**：特展吸引逾1.5萬人參觀創下單日新高，總統到場參觀並勉勵團隊。"
new, info, p = run(t, arts=LI)
check("約數有相近的數字：不刪", new == t, (new, info))
new, info, p = run(t.replace("1.5", "8.5"), arts=LI)
check("約數差很多仍拿掉", info["removed"], (new, info))

print("=== 三之六、第五輪審查找到的情況 ===")
hit4, hit6 = "民進黨團批：數發部該打屁股", N6
text = HEAD + "自由時報強調民進黨團批數發部，鏡報則聚焦新北藍白合不會改變。"
c = [claim("民進黨團批數發部", "自由時報", "A4", hit4), claim("藍白合不會改變", "鏡報", "A6", hit6)]
new, info, p = run(text, [c], [c], "")
check("兩家互換：擋", info["removed"], (new, info))
text = HEAD + "鏡報報導新北藍白合不會改變，自由時報則較少提到。"
c = [claim("藍白合不會改變", "鏡報", "A6", hit6)]
new, info, p = run(text, [c], [c], "")
check("說沒報的那家才有寫：擋", info["removed"], (new, info))
NU = [{"source": "中央社", "title": "2026年集會現場湧入群眾，張清照得票率52%當選 - 中央社", "snippet": "共15,379人參觀"}]
for t, keep in (("現場湧入逾2200人參加集會", False), ("張清照拿下破56%得票率當選", False), ("特展吸引逾1.5萬人參觀", True), ("特展吸引近1.5萬人參觀", False)):
    t = "**【多方對照事實摘要】**：" + t + "，各界持續關注後續發展情況。"
    new, info, p = run(t, arts=NU)
    check(f"約數：{t[14:28]}", (new == t) == keep, (new, info))

print("=== 四、出狀況時 ===")
new, info, p = run(R1, [bad1], [bad1], RuntimeError("x"))
check("改寫時 AI 失敗：拿掉對不上的句子", "中俄" not in new, new)
new, info, p = run(R1, [bad1], [bad1], "", check=lambda t: "太短")
check("拿掉後缺必要欄位：改回原報告並留紀錄", new == R1 and info["reverted"] == "太短")
try:
    run(R1, [])
    check("AI 沒回答：丟例外，由外層保留原報告", False)
except ValueError:
    check("AI 沒回答：丟例外，由外層保留原報告", True)
same, info = fx.enforce_cites(R1, ARTS, [])
check("沒有金鑰：報告照原樣", same == R1 and "error" in info and "未完成" in cc.summary_lines(info)[0])
wrong, planted = cc.plant_errors(R1, ARTS, [], fx.same_outlet)
check("故意引錯媒體（試跑用）", len(planted) == 1 and "中央廣播電臺報導" not in wrong, wrong)

print("=== 五、快照：AI 全部回答對不上，也不能缺必要欄位 ===")
hist = json.load(open(os.path.join(DATA, "news_history.json"), encoding="utf-8"))
bad = []
for e in hist:
    def nope(prompt):
        return json.dumps({"units": [{"id": i, "claims": [claim("x", "")]} for i in re.findall(r"^(C[\d-]+)｜", prompt, re.M)]})
    new, info = cc.enforce(e["report"], e["sources"], [], nope, fx.same_outlet, fx.camp_key_of)
    lost = set(fx.find_missing_markers(new)) - set(fx.find_missing_markers(e["report"]))
    if lost or (fx.validate_report(new) and not fx.validate_report(e["report"])):
        bad.append((e["id"], lost, fx.validate_report(new)))
check(f"{len(hist)} 期", not bad, bad[:3])

print(f"\n通過 {sum(results)}／{len(results)}")
sys.exit(0 if all(results) else 1)
