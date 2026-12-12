# -*- coding: utf-8 -*-
"""英文版 v5.2 測試：12/8–12/9 再試跑的 A 類錯誤回歸、不誤報，加上新檢查的單元測試。
用法：python tests/run_tests.py（會自動準備資料）；或 python tests/test_v52.py <程式與對照表資料夾> <資料資料夾>"""
import os, sys, json, shutil, tempfile, copy

SRC = sys.argv[1]; DATA = sys.argv[2]
tmp = tempfile.mkdtemp()
for f in ("english_edition.py", "glossary_en.json"):
    shutil.copy(os.path.join(SRC, f), tmp)
for f in ("news_history.json", "media_spectrum.json", "news_history_en.json"):
    shutil.copy(os.path.join(DATA, f), tmp)
os.environ["GEMINI_API_KEY"] = "dummy"
os.environ.pop("GITHUB_STEP_SUMMARY", None)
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
    d = {k: item[k] for k in ee.TEXT_FIELDS}
    d["framing"] = copy.deepcopy(item["framing"]); d["context_notes"] = list(item.get("context_notes", []))
    d["names_not_in_glossary"] = [dict(n) for n in item.get("names_to_check", [])]
    return d

def run_checks(i, glossary=gl):
    d = as_ai_output(en[i]); e = zh[i]; ppl = ee.allowed_people(glossary)
    fixes = ee.autofix_listed(d, glossary) + ee.autofix(d, ee.entry_people(e, glossary), ppl)
    return d, fixes, ee.validate(d, ee.number_table(e), ppl, e, glossary)

print("=== 一、對照表 v5 ===")
# v5.3 起對照表升到 v6；這裡只確認不低於 v5
check("對照表版本是 v5 以上", int(gl["version"].split("v")[-1]) >= 5, gl["version"])
by_zh = {p["zh"]: p for p in gl["people"]}
check("小笠原欣幸 = Yoshiyuki Ogasawara，有出處", by_zh.get("小笠原欣幸", {}).get("en") == "Yoshiyuki Ogasawara" and by_zh["小笠原欣幸"].get("source"))
check("陳以信 = Chen I-hsin，有出處", by_zh.get("陳以信", {}).get("en") == "Chen I-hsin" and by_zh["陳以信"].get("source"))
terms = {t["zh"]: t for sec in ("institutions", "terms") for t in gl[sec]}
check("中常會不再寫死 KMT", "KMT" not in terms["中常會"]["en"], terms["中常會"]["en"])
check("各黨中常會、中執會有獨立條目", terms["民進黨中常會"]["en"] == "DPP Central Standing Committee"
      and terms["國民黨中常會"]["en"] == "KMT Central Standing Committee" and terms["民進黨中執會"]["en"] == "DPP Central Executive Committee")
check("新條目都有出處或標 uncertain", all(t.get("source") or t.get("status") == "uncertain"
      for t in [by_zh["小笠原欣幸"], by_zh["陳以信"], terms["民進黨中常會"], terms["國民黨中常會"], terms["民進黨中執會"], terms["閹割"]]))
g0745 = ee.glossary_for(zh["20261209_0745"], gl, O)
check("12/9 早報給 AI 的對照：民進黨中常會 = DPP，沒有 KMT 中常會", "民進黨中常會 = DPP Central Standing Committee" in g0745
      and "KMT Central Standing Committee" not in g0745)

print("\n=== 二、回歸：12/8–12/9 再試跑 ===")
d, fx, pr = run_checks("20261209_0745")
check("A 12/9 早報：民進黨中常會寫成 KMT Central Standing Committee → 擋下", any("黨務機關寫錯黨" in p for p in pr), str(pr))
d, fx, pr = run_checks("20261209_1145")
blob = json.dumps(d, ensure_ascii=False)
check("A 12/9 午報：Koike Koichi → 自動改成對照表 Yoshiyuki Ogasawara", "Yoshiyuki Ogasawara" in blob and "Koike Koichi" not in blob, str(fx))
check("12/9 午報改完沒有其他問題", pr == [], str(pr))
old = copy.deepcopy(gl); old["people"] = [p for p in old["people"] if p["zh"] != "小笠原欣幸"]
d, fx, pr = run_checks("20261209_1145", old)
check("A 12/9 午報（對照表沒有這個人時）：外國人名自己拼 → 擋下", any("外國人名" in p for p in pr), str(pr))
for i in ("20261208_1845", "20261209_1845", "20261207_1845", "20261204_1845"):
    d, fx, pr = run_checks(i)
    check(f"沒有誤報：{i}", pr == [], str(pr))
hits = [i for i in sorted(en) if any("黨務機關" in p or "外國人名" in p for p in run_checks(i)[2])]
check("17 期裡新檢查只抓到 12/9 早報", hits == ["20261209_0745"], str(hits))

print("\n=== 三、單元測試：外國人名 ===")
base = as_ai_output(en["20261208_1845"]); e = zh["20261208_1845"]
d = copy.deepcopy(base); d["what_all_sides_report"] += " A Japanese scholar said the result was expected."
d["names_not_in_glossary"] = [{"zh": "山田太郎", "en": "a Japanese scholar", "type": "person", "origin": "other"}]
check("寫成身分描述（a Japanese scholar）→ 放行", not any("外國人名" in p for p in ee.validate(d, [], people, e, gl)))
out = ee.clean(d, None, gl); out.pop("_zh_added")
check("身分描述後面補中文名（句首大寫也補）", "A Japanese scholar (山田太郎) said" in out["what_all_sides_report"], out["what_all_sides_report"][-80:])
d = copy.deepcopy(base); d["what_all_sides_report"] += " Taro Yamada said the result was expected."
d["names_not_in_glossary"] = [{"zh": "山田太郎", "en": "Taro Yamada", "type": "person", "origin": "other"}]
check("外國人名自己拼 → 擋下", any("外國人名" in p for p in ee.validate(d, [], people, e, gl)))
e2 = copy.deepcopy(e); e2["report"] += "\n日本學者山田太郎（Taro Yamada）表示。"
check("中文有寫英文拼法 → 放行", not any("外國人名" in p for p in ee.validate(d, [], people, e2, gl)))
d["names_not_in_glossary"][0]["origin"] = ""
check("origin 沒寫（舊資料）→ 不判斷", not any("外國人名" in p for p in ee.validate(d, [], people, e, gl)))
d["names_not_in_glossary"] = [{"zh": "某基金會", "en": "Sakura Foundation", "type": "organisation", "origin": "other"}]
check("機構不在這條檢查範圍", not any("外國人名" in p for p in ee.validate(d, [], people, e, gl)))
d = copy.deepcopy(base); d["names_not_in_glossary"] = [{"zh": "小笠原欣幸", "en": "a Japanese scholar", "type": "person", "origin": "other"}]
ee.autofix_listed(d, gl)
check("對照表有的人寫成身分描述：不換成人名，保留讓程式補中文名", d["names_not_in_glossary"] and d["names_not_in_glossary"][0]["en"] == "a Japanese scholar")

print("\n=== 三之二、單元測試：有連字號的拼音人名（12/9 午報診斷重產：李明璇 → Li Ming-xuan） ===")
def pinyin_hit(txt, listed=None):
    d = copy.deepcopy(base); d["what_all_sides_report"] += " " + txt
    d["names_not_in_glossary"] = listed or []
    # v5.4：拼音人名改成提醒（pinyin_names），不再讓 validate 退回
    assert not any("拼音" in p for p in ee.validate(d, [], people))
    return bool(ee.pinyin_names(d, people))
check("Li Ming-xuan → 列為提醒", pinyin_hit("Li Ming-xuan said so."))
check("Chen Zhi-hao、Wang Ci-wei → 列為提醒", pinyin_hit("Chen Zhi-hao said so.") and pinyin_hit("Wang Ci-wei said so."))
check("威妥瑪式 Lee Ming-hsuan、Tsai Tsung-hsien、Chang Chih-cheng → 放行",
      not pinyin_hit("Lee Ming-hsuan, Tsai Tsung-hsien and Chang Chih-cheng said so."))
check("一般英文 Taiwan Cross-strait、Pro-democracy 不會誤判", not pinyin_hit("Taiwan Cross-strait ties and Pro-democracy groups."))
check("中國大陸人士標 PRC → 放行", not pinyin_hit("Chen Zhi-hao said so.", [{"zh": "陳志豪", "en": "Chen Zhi-hao", "type": "person", "origin": "PRC"}]))
check("對照表有賴士葆 = Lai Shyh-bao（立法院官方英文姓名）", by_zh.get("賴士葆", {}).get("en") == "Lai Shyh-bao")

print("\n=== 四、單元測試：黨務機關 ===")
def organ(zh_report, english):
    return ee.party_organ_problems({"report": zh_report, "sources": []}, english)
check("中文國民黨團、英文 DPP caucus → 擋下", organ("國民黨團今天表示", "The DPP caucus said") != [])
check("中文國民黨團、英文 KMT caucus → 放行", organ("國民黨團今天表示", "The KMT caucus said") == [])
check("中文只有民進黨中常會、英文 Central Standing Committee of the KMT → 擋下", organ("賴清德於民進黨中常會表示", "at the Central Standing Committee of the KMT") != [])
check("中文沒寫哪一黨的中常會 → 不判斷", organ("中常會今天通過", "the KMT Central Standing Committee approved") == [])
check("兩黨中常會都有 → 兩個都放行", organ("民進黨中常會與國民黨中常會", "the DPP Central Standing Committee and the KMT's Central Standing Committee") == [])
check("Kuomintang (KMT) Central Standing Committee 也認得", organ("民進黨中常會", "the Kuomintang (KMT) Central Standing Committee") != [])
check("中執會和中常會分開算", organ("民進黨中執會、國民黨中常會", "the KMT Central Executive Committee") != [])

print("\n=== 五、單元測試：標題 ===")
tc = ee.title_case
check("To、For、And 改回小寫", tc("Lai Says KMT To Blame For Budget And Cash Delays") == "Lai Says KMT to Blame for Budget and Cash Delays", tc("Lai Says KMT To Blame For Budget And Cash Delays"))
check("開頭、結尾的小字維持大寫", tc("The Fight They Are Up For") == "The Fight They Are Up For", tc("The Fight They Are Up For"))
check("冒號後面算開頭", tc("Budget Fight: A New Round") == "Budget Fight: A New Round", tc("Budget Fight: A New Round"))
check("Up 不改（片語動詞）", tc("Ko Steps Up Pressure On KMT") == "Ko Steps Up Pressure on KMT", tc("Ko Steps Up Pressure On KMT"))
check("全小寫標題照舊改成每字大寫", tc("kmt faces internal reckoning after poll losses") == "Kmt Faces Internal Reckoning After Poll Losses" or tc("kmt faces internal reckoning after poll losses").startswith("Kmt Faces"))
check("縮寫、NT$ 不動", tc("Cabinet Rejects NT$20,000 Payout As KMT Objects") == "Cabinet Rejects NT$20,000 Payout as KMT Objects", tc("Cabinet Rejects NT$20,000 Payout As KMT Objects"))

print("\n=== 六、提示詞 ===")
basis = ee.basis_of(zh["20261209_0745"]); scores = ee.extract_scores(zh["20261209_0745"]["report"])
p = ee.build_prompt(zh["20261209_0745"], gl, O, basis, scores, False)
check("產生提示詞有 B 類規則（個人說法、批評合併、提出者）", "Attribute every statement" in p and "Keep separate criticisms separate" in p and "party figures" in p)
check("產生提示詞有黨務機關規則與外國人名規則", "Party bodies" in p and "a Japanese scholar" in p)
r = ee.build_review_prompt(zh["20261209_0745"], as_ai_output(en["20261209_0745"]))
check("AI 對照檢查要逐一核對黨務機關、外國人名、B 類", "party body" in r and "non-Taiwanese person" in r and "merged into one" in r)
# v5.4：拼法不報的範圍放寬到所有中文人名（台灣、中國大陸），日韓與歐美人名仍要逐一核對
check("AI 對照檢查只排除中文人名拼法，外國人名仍要查",
      "romanisation or spelling of Chinese names" in r and "including American and European names" in r)

print(f"\n=== {sum(results)}/{len(results)} 通過 ===")
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(0 if all(results) else 1)
