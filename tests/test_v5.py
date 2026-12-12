# -*- coding: utf-8 -*-
"""英文版 v5 測試：用 12/4–12/7 試跑的真實輸出（11 期）做回歸測試，加上新功能的單元測試。
（原樹屋 test_v5_20261207v2.py，38 項）
用法：python tests/run_tests.py（會自動準備資料）；或 python tests/test_v5.py <程式與對照表資料夾> <資料資料夾（news_history.json、news_history_en.json、media_spectrum.json）>"""
import os, sys, json, shutil, tempfile, copy

SRC = sys.argv[1]; DATA = sys.argv[2]
tmp = tempfile.mkdtemp()
for f in ("english_edition.py", "glossary_en.json"):
    shutil.copy(os.path.join(SRC, f), tmp)
for f in ("news_history.json", "media_spectrum.json", "news_history_en.json"):
    shutil.copy(os.path.join(DATA, f), tmp)
os.environ["GEMINI_API_KEY"] = "dummy"
os.environ.pop("GITHUB_STEP_SUMMARY", None)
os.environ.pop("ENGLISH_REVIEW", None)
sys.path.insert(0, tmp)
import english_edition as ee

results = []
def check(name, cond, detail=""):
    results.append(bool(cond)); print(("✅" if cond else "❌"), name, detail)

zh = {e["id"]: e for e in json.load(open(os.path.join(tmp, "news_history.json"), encoding="utf-8"))}
en = {e["id"]: e for e in json.load(open(os.path.join(tmp, "news_history_en.json"), encoding="utf-8"))}
gl = json.load(open(os.path.join(tmp, "glossary_en.json"), encoding="utf-8"))
rules = json.load(open(os.path.join(tmp, "media_spectrum.json"), encoding="utf-8"))
O = ee.Outlets(rules, gl)
people = ee.allowed_people(gl)

def as_ai_output(item):
    """把存檔的英文版還原成 AI 輸出的樣子（names_to_check 改回 names_not_in_glossary）。"""
    d = {k: item[k] for k in ee.TEXT_FIELDS}
    d["framing"] = copy.deepcopy(item["framing"]); d["context_notes"] = list(item.get("context_notes", []))
    d["names_not_in_glossary"] = [dict(n) for n in item.get("names_to_check", [])]
    return d

def problems_of(i):
    d = as_ai_output(en[i]); e = zh[i]
    fixes = ee.autofix_listed(d, gl) + ee.autofix(d, ee.entry_people(e, gl), people)
    return d, fixes, ee.validate(d, ee.number_table(e), people, e, gl)

print("=== 一、回歸測試：試跑 11 期的真實輸出 ===")
P = {}
for i in sorted(en):
    d, fixes, probs = problems_of(i); P[i] = (d, fixes, probs)
    print(f"   {i}：修正 {fixes or '無'}；問題 {probs or '無'}")
def has(i, word): return any(word in p for p in P[i][2])

check("A 12/5 晚報：電話民調寫成網路民調 → 擋下", has("20261205_1845", "網路民調"))
check("A 12/6 早報：林家興 Lin Chia-hing → 自動改成對照表 Lin Chia-hsing",
      "Lin Chia-hsing" in P["20261206_0745"][0]["source_trail"] + P["20261206_0745"][0]["what_all_sides_report"]
      and not any("Lin Chia-hing" in str(v) for v in P["20261206_0745"][0].values()), str(P["20261206_0745"][1]))
check("A 12/6 晚報：副市長寫成 mayoral positions → 擋下", has("20261206_1845", "deputy mayor"))
check("A 12/7 早報：廢除非核家園公投寫成 anti-nuclear referendum → 擋下", has("20261207_0745", "anti-nuclear") or has("20261207_0745", "Anti-Nuclear"))
check("A 12/7 午報：秦慧珠 Qin Huizhu → 自動改成對照表 Chin Huei-chu",
      "Chin Huei-chu" in json.dumps(P["20261207_1145"][0], ensure_ascii=False) and "Qin Huizhu" not in json.dumps(P["20261207_1145"][0], ensure_ascii=False))
check("B 12/7 午報：背景說明塞進正文 → 擋下", has("20261207_1145", "背景說明"))
check("B 12/5 午報：「未經授權」寫成事實 → 擋下", has("20261205_1145", "unauthorized") or has("20261205_1145", "Unauthorized"))
check("B 12/6 早報：without authorization → 擋下", has("20261206_0745", "涉嫌侵權"))
check("B 12/6 早報：street-sweeping → 擋下", has("20261206_0745", "street campaigning"))
check("B 12/5 早報、12/6 午報：accumulated surplus → 擋下", has("20261205_0745", "accumulated") and has("20261206_1145", "accumulated"))
check("B 12/4 午報、12/5 早報：smaller parties → 擋下", has("20261204_1145", "smaller parties") and has("20261205_0745", "smaller parties"))
check("沒有誤報：12/7 晚報（人工判斷完全正確）沒有問題", P["20261207_1845"][2] == [], str(P["20261207_1845"][2]))
check("沒有誤報：12/4 晚報沒有問題", P["20261204_1845"][2] == [], str(P["20261204_1845"][2]))

print("\n=== 二、單元測試 ===")
base = as_ai_output(en["20261207_1845"])
d = copy.deepcopy(base); d["what_all_sides_report"] += " Councilor Wang Xiaoming spoke."
d["names_not_in_glossary"] = [{"zh": "王小明", "en": "Wang Xiaoming", "type": "person", "origin": "Taiwan"}]
# v5.4（使用者 12/12 放寬人名拼音審查）：拼音人名不再退回，改成提醒；人名後面一律補中文名
check("台灣人用拼音（標 Taiwan）→ v5.4 不退回", not any("拼音" in p for p in ee.validate(d, [], people)))
check("台灣人用拼音（標 Taiwan）→ 列為人名提醒", any("拼音" in w and "Wang Xiaoming" in w for w in ee.name_warnings(d, people)))
d["names_not_in_glossary"][0]["origin"] = "PRC"
check("中國大陸人士用拼音（標 PRC）→ 不提醒", not ee.pinyin_names(d, people))
d = copy.deepcopy(base); d["headline"] = "Huang Quits Party Post as Ko Criticises Leadership"
check("英文單字不會被當成拼音人名（Huang Quits、Ko Criticises）", not ee.pinyin_names(d, people))

d = copy.deepcopy(base)
d["source_trail"] = "Commentator Chou Hsuan posted first. Later Chou Hsuan added more."
d["names_not_in_glossary"] = [{"zh": "周軒", "en": "Chou Hsuan", "type": "person", "origin": "Taiwan"}]
out = ee.clean(d, None, gl); added = out.pop("_zh_added")
check("對照表沒有的人：第一次出現補上中文名，只補一次",
      out["source_trail"] == "Commentator Chou Hsuan (周軒) posted first. Later Chou Hsuan added more.", out["source_trail"])
check("補中文名後，validate 不把它當成英文裡的中文字", not any("中文字" in p for p in ee.validate(
      dict(d, source_trail=out["source_trail"]), [], people)))
d2 = copy.deepcopy(d); d2["headline"] = "Chou Hsuan 周軒 Posts"
check("標題裡的中文字仍然擋下", any("中文字" in p for p in ee.validate(d2, [], people)))

check("標題每字大寫", ee.title_case("kuomintang party membership campaign using grimace image draws copyright questions")
      == "Kuomintang Party Membership Campaign Using Grimace Image Draws Copyright Questions")
check("標題已大寫的字不動、小字不大寫", ee.title_case("KMT Faces a Split over NT$20,000 plan for Chiang Wan-an")
      == "KMT Faces a Split over NT$20,000 Plan for Chiang Wan-an", ee.title_case("KMT Faces a Split over NT$20,000 plan for Chiang Wan-an"))

s0 = ee.extract_scores(zh["20261206_0745"]["report"]); s1, dropped = ee.check_scores(s0)
check("可靠度分項超過滿分（12/6 早報 30/25）→ 只留總分", dropped and s1["parts"] == [] and s1["score"] == s0["score"], json.dumps(s0, ensure_ascii=False))
s2, dropped2 = ee.check_scores(ee.extract_scores(zh["20261207_1845"]["report"]))
check("正常的分項照常顯示", not dropped2 and len(s2["parts"]) == 4)

links = ee.pick_links(zh["20261206_0745"], O)
names = [l["outlet"] for l in links]
check("原文連結：同一家媒體只出現一次（12/6 早報 Nextapple）", len(names) == len(set(names)), str(names))

found = sum(1 for e in zh.values() if len(ee.field_sources(e)) == 3)
check("盲點三欄的中文原段：30 期都找得到", found == len(zh), f"{found}/{len(zh)}")

p_no = ee.build_prompt(zh["20261205_1845"], gl, O, ee.basis_of(zh["20261205_1845"]), ee.extract_scores(""), False)
check("中文沒提網路民調：提示詞不給網路民調說明，並要求不要說自選樣本",
      "self-selected respondents and is not a representative" not in p_no and "Do NOT call any poll self-selected" in p_no)
fake = copy.deepcopy(zh["20261205_1845"]); fake["report"] += "\n某網路投票顯示六成支持。"
p_yes = ee.build_prompt(fake, gl, O, ee.basis_of(fake), ee.extract_scores(""), False)
check("中文提到網路投票：提示詞才給網路民調說明", "self-selected respondents and is not a representative" in p_yes)
check("提示詞有 FIELD SOURCES 與背景短稱", "FIELD SOURCES" in p_no and "short form for use inside a sentence" in p_no)

notes = ee.fix_context_notes(["The Legislative Yuan, Taiwan's legislature serves as the nation's lawmaking body.",
                              "The Executive Yuan, Taiwan's Cabinet, headed by the premier."], gl)
check("背景說明換成對照表的完整句子", notes == ["The Legislative Yuan is Taiwan's legislature.",
                                               "The Executive Yuan is Taiwan's Cabinet and is headed by the premier."], str(notes))

d = {"framing": [{"camp": "neutral", "summary": "Provided an unbiased report and a factual account of the poll."}]}
ee.autofix(d, [], people)
check("v5.1：framing 的 factual／unbiased 形容詞直接刪掉，並修正 a／an",
      d["framing"][0]["summary"] == "Provided a report and an account of the poll.", d["framing"][0]["summary"])
item_md = dict(en["20261206_0745"]); item_md["reliability"] = {"score": 70, "parts": []}
check("v5.1：沒有分項時，可靠度那一行不會出現「. .」", ". ." not in ee.render_markdown(item_md))

print("\n=== 三、AI 對照檢查流程（模擬） ===")
GOOD = as_ai_output(en["20261207_1845"])
class Fake:
    def __init__(self, reviews):
        self.reviews = list(reviews); self.gen = 0; self.rev = 0; self.prompts = []
    def __call__(self, prompt, thinking=None, max_tokens=None):
        self.prompts.append(prompt)
        if thinking is None:
            self.gen += 1
            return json.dumps(GOOD, ensure_ascii=False), {"promptTokenCount": 7000, "candidatesTokenCount": 900}
        self.rev += 1
        r = self.reviews.pop(0)
        if isinstance(r, Exception):
            raise r
        return json.dumps({"issues": r}, ensure_ascii=False), {"promptTokenCount": 6000, "candidatesTokenCount": 100}
quote = GOOD["what_all_sides_report"][:40]
E = zh["20261207_1845"]

f = Fake([[]]); ee.call_gemini = f
item, log = ee.generate(E, gl, O)
check("沒有意見：一次通過，產生 1 次＋檢查 1 次，標 ok", item and log["calls"] == 1 and log["review_calls"] == 1 and item["review"]["status"] == "ok")

f = Fake([[{"field": "what_all_sides_report", "english": quote, "problem": "role is wrong"}], []]); ee.call_gemini = f
item, log = ee.generate(E, gl, O)
check("第 1 次有意見、第 2 次沒有：重寫一次後通過", item and log["calls"] == 2 and log["review_calls"] == 2 and item["review"]["status"] == "ok")
check("重寫時有附上 AI 對照檢查的意見", "AI 對照檢查" in f.prompts[2] and "role is wrong" in f.prompts[2])

f = Fake([[{"field": "x", "english": quote, "problem": "p1"}]] * 3); ee.call_gemini = f
item, log = ee.generate(E, gl, O)
check("3 次都有意見：存檔但標 flagged（網站不顯示）", item and item["review"]["status"] == "flagged" and log["calls"] == 3 and len(item["review"]["issues"]) == 1)

f = Fake([[{"field": "x", "english": "this sentence is not in the brief at all", "problem": "made up"}]]); ee.call_gemini = f
item, log = ee.generate(E, gl, O)
check("檢查的 AI 引用了英文版沒有的句子：不算數", item and log["calls"] == 1 and item["review"]["status"] == "ok")

f = Fake([RuntimeError("timeout")]); ee.call_gemini = f
item, log = ee.generate(E, gl, O)
check("檢查呼叫失敗：照常產出，標 error", item and item["review"]["status"] == "error" and log["review_errors"])

os.environ["ENGLISH_REVIEW"] = "off"
import importlib; importlib.reload(ee); ee.call_gemini = Fake([])
item, log = ee.generate(E, gl, ee.Outlets(rules, gl))
check("ENGLISH_REVIEW=off：不做檢查", item and log["review_calls"] == 0 and item["review"]["status"] == "off")

print(f"\n=== {sum(results)}/{len(results)} 通過 ===")
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(0 if all(results) else 1)
