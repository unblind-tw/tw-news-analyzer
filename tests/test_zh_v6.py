# -*- coding: utf-8 -*-
"""中文報告 v6：人物職務、當事人陣營符號、盲點出處（2026-12-14 全面稽核後的第一週改版）。
用法：python tests/run_tests.py（會自動準備資料）；或 python tests/test_zh_v6.py <程式資料夾> <資料資料夾>

檢查：
1. roles_zh.json 格式正確、現任者都在 glossary_en.json；過了 review_by 就不檢查。
2. 提示詞用的人物清單：現任職務、卸任者、黨籍符號。
3. 當事人表態 🟦🟩⬜ 照黨籍改正：只改符號、不動 🏛️、一行兩人或不認識的人不改、只改當事人表態那一段。
4. 「職位＋別人的名字」「卸任者＋現任職稱」抓得到，「前／創黨／時任」不誤判；最後手段加「前」。
5. 盲點出處引同陣營媒體抓得到（含中時、三立等簡稱），引其他陣營或公媒不算；整段包在括號裡會拿掉最外層。
6. 30 期快照：新檢查不會出錯；改符號前後除了符號一字不差；「未見明顯資訊落差」的寫法通過必要欄位檢查。
7. 提示詞有新規則（第 9～11 條、資料三、人物對照），舊的「公媒查證細節」寫法拿掉了。
"""
import json
import os
import re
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


# ---------- 1. roles_zh.json ----------
roles = json.load(open(os.path.join(SRC, "roles_zh.json"), encoding="utf-8"))
glossary_people = {p["zh"]: p for p in json.load(open(os.path.join(SRC, "glossary_en.json"), encoding="utf-8"))["people"]}
pos_ok = all(set(p) >= {"position", "holder", "aliases", "review_by", "source"} for p in roles["positions"])
check("roles_zh.json 職位欄位齊全", pos_ok)
check("roles_zh.json review_by 是日期", all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", p["review_by"]) for p in roles["positions"]))
missing_holder = [p["holder"] for p in roles["positions"] if p["holder"] not in glossary_people]
check("現任者都在 glossary_en.json（黨籍查得到）", not missing_holder, "、".join(missing_holder))
check("卸任者欄位齊全", all(set(f) >= {"name", "now", "wrong_titles", "source"} for f in roles["former"]))
check("柯文哲列在卸任者、現任民眾黨主席是黃國昌",
      any(f["name"] == "柯文哲" for f in roles["former"])
      and any(p["position"] == "民眾黨主席" and p["holder"] == "黃國昌" for p in roles["positions"]))
check("黨籍：黃國昌、江和樹是民眾黨", fx.PEOPLE_PARTY.get("黃國昌") == "TPP" and fx.PEOPLE_PARTY.get("江和樹") == "TPP",
      f"{fx.PEOPLE_PARTY.get('黃國昌')} {fx.PEOPLE_PARTY.get('江和樹')}")

act, stale = fx.active_positions("2026-12-15")
check("12/15：8 個職位都有效", len(act) == len(roles["positions"]) and not stale, f"{len(act)}/{len(stale)}")
act2, stale2 = fx.active_positions("2027-01-21")
check("1/21：行政院長、行政院發言人過期不檢查", {p["position"] for p in stale2} == {"行政院長", "行政院發言人"},
      "、".join(p["position"] for p in stale2))
check("過期職位不檢查（1/21 寫別人當行政院長不報錯）", not fx.find_role_problems("行政院長賴清德", "2027-01-21")
      and fx.find_role_problems("行政院長賴清德", "2026-12-15"))

# ---------- 2. 提示詞人物清單 ----------
ctx = fx.roles_context("黃國昌批評卓榮泰，柯文哲、江和樹也到場", "2026-12-15")
check("清單：黃國昌 現任民眾黨主席＋⬜", "- 黃國昌：現任民眾黨主席；民眾黨（當事人表態用 ⬜）" in ctx, ctx)
check("清單：卓榮泰 現任行政院長＋🟩", "- 卓榮泰：現任行政院長；民進黨（當事人表態用 🟩）" in ctx)
check("清單：柯文哲 寫創黨主席（前主席）", "柯文哲：民眾黨創黨主席（前主席）" in ctx)
check("清單：江和樹 只有黨籍", "- 江和樹：民眾黨（當事人表態用 ⬜）" in ctx)
check("清單：每人只列一次", len(ctx.splitlines()) == 4, str(len(ctx.splitlines())))
check("清單：沒人時有提示", fx.roles_context("沒有任何人名") == "（本期資料沒有對照表裡的人物）")
ctx_late = fx.roles_context("卓榮泰", "2027-01-21")
check("清單：過期職位不寫現任", "現任行政院長" not in ctx_late and "民進黨" in ctx_late, ctx_late)

# ---------- 3. 當事人陣營符號 ----------
r = ("**【當事人表態對照】**（說明）：\n- 🟦 黃國昌：批國民黨團進團出\n- 🟦 **江和樹**：團結\n- 🏛️ 卓榮泰：不副署\n"
     "- 🟩 鄭麗文、黃國昌：聯手\n- 🟩 民進黨團：反對\n- ⬜ 不認識的人：說明\n\n---\n### 1. 🧭 x\n- 🟦 黃國昌：第 1 段不改\n")
fixed, n, notes = fx.fix_party_emoji(r)
check("符號：改了 2 處（黃國昌、江和樹）", n == 2 and notes == ["黃國昌 🟦→⬜", "江和樹 🟦→⬜"], str(notes))
check("符號：🏛️ 不動", "- 🏛️ 卓榮泰：不副署" in fixed)
check("符號：一行兩人不動", "- 🟩 鄭麗文、黃國昌：聯手" in fixed)
check("符號：沒有人名不動", "- 🟩 民進黨團：反對" in fixed and "- ⬜ 不認識的人：說明" in fixed)
check("符號：第 1 段不動", "- 🟦 黃國昌：第 1 段不改" in fixed)
check("符號：粗體人名照樣改", "- ⬜ **江和樹**：團結" in fixed)
check("符號：改兩次和一次相同", fx.fix_party_emoji(fixed)[0] == fixed and fx.fix_party_emoji(fixed)[1] == 0)
check("符號：沒有當事人表態段落就不動", fx.fix_party_emoji("### 1. x\n- 🟦 黃國昌：x")[1] == 0)

# ---------- 4. 職務 ----------
def quotes(t, today="2026-12-15"):
    return [i["quote"] for i in fx.find_role_problems(t, today)]


check("職務：民眾黨主席柯文哲 → 抓到", quotes("民眾黨主席柯文哲表示") == ["民眾黨主席柯文哲"], str(quotes("民眾黨主席柯文哲表示")))
check("職務：黨主席柯文哲 → 抓到", quotes("黨主席柯文哲說") == ["黨主席柯文哲"])
check("職務：國民黨主席朱立倫 → 抓到", quotes("國民黨主席朱立倫") == ["國民黨主席朱立倫"])
ok_texts = ["前民眾黨主席柯文哲", "民眾黨創黨主席柯文哲", "時任國民黨主席朱立倫", "曾任民眾黨主席柯文哲", "副總統蕭美琴",
            "總統府發言人郭雅慧", "總統賴清德", "民眾黨主席黃國昌", "行政院長卓榮泰", "行政院長期以來", "柯文哲主席", "國民黨團總召傅崐萁"]
bad = [t for t in ok_texts if quotes(t)]
check("職務：正確寫法不誤判", not bad, "、".join(bad))
one = fx.find_role_problems("民眾黨主席柯文哲表示，民眾黨主席柯文哲又說")
check("職務：同一個錯只列一次", len(one) == 1, str(len(one)))
check("職務：問題種類是 role", all(i["kind"] == "role" and i["by"] == "rule" for i in fx.find_role_problems("民眾黨主席柯文哲")))
t = "民眾黨主席柯文哲表示，前民眾黨主席柯文哲也說，國民黨主席朱立倫"
ff = fx.fix_former_titles(t, fx.find_role_problems(t))
check("最後手段：卸任者加「前」、其他不動",
      ff == "前民眾黨主席柯文哲表示，前民眾黨主席柯文哲也說，國民黨主席朱立倫", ff)
check("最後手段：加完不再報錯", not [q for q in quotes(ff) if q.endswith("柯文哲")])

# ---------- 5. 盲點出處 ----------
def blind(blue, green):
    return ("### 2. 🕳️ 同溫層盲點分析（Blindspot Analysis）\n"
            f"- **只看泛藍／泛白媒體的受眾盲點**：{blue}\n- **只看泛綠媒體的受眾盲點**：{green}\n\n### 3. 🕵️‍♂️ x\n")


def probs(blue, green):
    return fx.find_blindspot_citation_problems(blind(blue, green))


check("盲點：藍白盲點引中時 → 抓到", len(probs("政院說明補助（見中時、自由時報報導）。", "國民黨質疑（見聯合報報導）。")) == 1)
check("盲點：藍白盲點引泛白媒體 → 抓到", any("只看泛藍" in p["quote"] for p in probs("x（見中央社、上報報導）。", "y（見TVBS報導）。"))
                                     == ("white" == fx.MEDIA_RULES["media"]["上報"]["camp"]))
check("盲點：綠營盲點引三立 → 抓到", [p["quote"] for p in probs("x（見自由時報報導）。", "國民黨質疑（見三立等報導）。")]
      == ["只看泛綠媒體的受眾盲點"])
check("盲點：引其他陣營和公媒 → 沒問題", not probs("政院說明（見自由時報、中央社報導）。另有數據（見公視報導）。",
                                         "在野質疑（見聯合報、TVBS報導）。"))
check("盲點：沒有出處 → 不判斷", not probs("本期兩邊報導重點相近，未見明顯資訊落差。", "本期兩邊報導重點相近，未見明顯資訊落差。"))
check("盲點：問題種類是 blindspot", all(p["kind"] == "blindspot" for p in probs("x（見中時報導）。", "y（見民視報導）。")))
check("盲點：簡稱都對得到光譜", all(fx.SHORT_OUTLETS[k] in fx.MEDIA_RULES["media"] for k in fx.SHORT_OUTLETS))

# 盲點整段包在全形括號裡（照抄提示詞格式）→ 拿掉最外層括號
W = "- **只看泛藍／泛白媒體的受眾盲點**：（綠營報導細節。（見上報、三立新聞報導）另一事較少呈現。（見more-news報導））"
check("括號：整段包住 → 拿掉最外層", fx.unwrap_blindspot_parens(W)
      == "- **只看泛藍／泛白媒體的受眾盲點**：綠營報導細節。（見上報、三立新聞報導）另一事較少呈現。（見more-news報導）")
for keep in ["- **只看泛綠媒體的受眾盲點**：國民黨說明（見聯合報報導）。另一事（見TVBS報導）。",
             "- **只看泛綠媒體的受眾盲點**：（見聯合報報導）中間（見TVBS報導）",
             "- **事實**：（整段括號但不是盲點）"]:
    check("括號：沒有整段包住就不動", fx.unwrap_blindspot_parens(keep) == keep, keep[:30])
check("括號：sanitize_report 會處理", "：（綠營" not in fx.sanitize_report(W))

fb = fx.build_feedback([], fx.find_role_problems("民眾黨主席柯文哲") + probs("x（見中時報導）。", "y（見TVBS報導）。"))
check("退回說明：職稱、盲點都有寫", "職稱寫錯" in fb and "盲點寫錯" in fb and "未見明顯資訊落差" in fb)

# ---------- 6. 30 期快照 ----------
history = json.load(open(os.path.join(DATA, "news_history.json"), encoding="utf-8"))
role_hits, blind_hits, emoji_hits, emoji_text_changed = 0, 0, 0, []
EMOJI_RE = re.compile("🟦|🟩|⬜")
for e in history:
    rep = e.get("report", "")
    role_hits += len(fx.find_role_problems(rep, "2026-12-15"))
    blind_hits += len(fx.find_blindspot_citation_problems(rep))
    new, n, _ = fx.fix_party_emoji(rep)
    emoji_hits += n
    if EMOJI_RE.sub("", new) != EMOJI_RE.sub("", rep) or len(new) != len(rep):
        emoji_text_changed.append(e.get("id"))
check("快照：括號處理不改任何一期（快照沒有整段包住的盲點）",
      all(fx.unwrap_blindspot_parens(e["report"]) == e["report"] for e in history))
print(f"   快照 30 期：職務問題 {role_hits}、盲點引同陣營 {blind_hits}、陣營符號改正 {emoji_hits}")
check("快照：改符號只動符號", not emoji_text_changed, "、".join(emoji_text_changed))
sample = history[0]["report"]
replaced = re.sub(r"(只看泛藍[^：:\n]*?[：:]\**\s*).+", r"\1本期兩邊報導重點相近，未見明顯資訊落差。", sample)
replaced = re.sub(r"(只看泛綠[^：:\n]*?[：:]\**\s*).+", r"\1本期兩邊報導重點相近，未見明顯資訊落差。", replaced)
check("快照：「未見明顯資訊落差」通過必要欄位檢查", not fx.find_missing_markers(replaced) and not fx.validate_report(replaced),
      str(fx.find_missing_markers(replaced)))
check("快照：新檢查不改原報告的一致性結果格式",
      all(set(i) >= {"quote", "problem", "by", "kind", "source_says"}
          for e in history for i in fx.find_role_problems(e["report"]) + fx.find_blindspot_citation_problems(e["report"])))

# ---------- 7. 提示詞 ----------
src = open(os.path.join(SRC, "fetch_and_analyze.py"), encoding="utf-8").read()
check("提示詞：第 9 條說話的人", "9. **說話的人要寫對**" in src)
check("提示詞：第 10 條陣營符號看黨籍", "10. **當事人陣營符號看黨籍，不看立場**" in src)
check("提示詞：第 11 條盲點要有根據", "11. **盲點要有根據（第 2 段）**" in src)
check("提示詞：資料三、人物對照", "【資料三：各陣營本期報導標題" in src and "{roles_text}" in src and "{camp_titles_text}" in src)
check("提示詞：拿掉「公媒查證細節」", "公媒查證細節" not in src)
check("提示詞：盲點 1～2 句", "同一行內 1～2 句具體事實" in src and "同一行內 2～3 句" not in src)
check("一致性檢查有跑新規則", "find_role_problems(report_md)" in src and "find_blindspot_citation_problems(report_md)" in src)

print(f"=== test_zh_v6：{sum(results)}/{len(results)} 通過")
sys.exit(0 if all(results) else 1)
