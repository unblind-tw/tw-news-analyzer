# -*- coding: utf-8 -*-
"""中文報告「缺失拼圖」標籤清理測試（《中文報告瑕疵交接單20261207v3》第 2 項）。
用法：python tests/run_tests.py（會自動準備資料）；或 python tests/test_zh_labels.py <程式資料夾> <資料資料夾>

檢查：
1. 快照 30 期裡 6 期被改字的標籤，清理後都變成標準寫法；
2. 只改到標籤本身，其他文字（含另外 24 期）一字不變；清兩次和清一次相同；
3. 官網（app.py）、Threads（threads_post.py）、英文版（english_edition.py）、必要欄位檢查抽到的內容，清理前後相同；
4. 不該改的寫法（冒號在粗體裡、沒有粗體、別的欄位）不會被改。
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


STD = "**🧩 各陣營都沒講的「缺失拼圖」（事實基準線）**"
check("標準寫法常數正確", fx.MISSING_PUZZLE_LABEL == STD)

# 交接單和 12/8、12/9 新出現的變體（快照 tests/data/news_history_20261209.json）
VARIANTS = {
    "20261209_1845": "**🧩 各陣營都沒講的篩選與缺失拼圖**",
    "20261208_0745": "**🧩 各陣營都沒講的黃國昌藍白合「缺失拼圖」（事實基準線）**",
    "20261207_1845": "**🧩 各陣營都沒講的專屬「缺失拼圖」（事實基準線）**",
    "20261207_1145": "**🧩 各陣營都沒講的礦世智能「缺失拼圖」（事實基準線）**",
    "20261204_1145": "**🧩 各陣營都沒講的環節（缺失拼圖）**",
    "20261203_1845": "**🧩 各陣營都沒講的設施拼圖（事實基準線）**",
}

history = json.load(open(os.path.join(DATA, "news_history.json"), encoding="utf-8"))
check("快照 30 期", len(history) == 30, str(len(history)))

# 各處抽「缺失拼圖」內容的規則（照抄各程式，確認清理不影響抽取）
APP_RE = re.compile(r"各陣營都沒講的[^：:\n]{0,12}?拼圖[^：:\n]*[：:\s\*]*(.+?)(?=\n-\s*\*\*🛡️|\n-\s*🛡️|\n###|\Z)", re.S)
THREADS_RE = re.compile(r"拼圖[^：:\n]*?[：:]\**\s*(.+)")


def extracts(report):
    sec3 = fx._report_section(report, 3)
    a = APP_RE.search(sec3)
    t = THREADS_RE.search(sec3)
    return (a.group(1).strip() if a else None, t.group(1).strip() if t else None)


print("=== 一、快照 30 期 ===")
changed, unchanged_ok, idem_ok, extract_ok, marker_ok = [], 0, 0, 0, 0
label_counts = {}
for e in history:
    before = e["report"]
    after = fx.sanitize_report(before)
    if after != before:
        changed.append(e["id"])
    if e["id"] in VARIANTS:
        v = VARIANTS[e["id"]]
        check(f"{e['id']} 變體改回標準", v in before and v not in after and STD in after, v)
        check(f"{e['id']} 只改標籤，其他一字不變", after == before.replace(v, STD))
    elif after == before:
        unchanged_ok += 1
    idem_ok += fx.sanitize_report(after) == after
    extract_ok += extracts(before) == extracts(after)
    marker_ok += not any("缺失拼圖" in m for m in fx.find_missing_markers(after))
    for line in after.split("\n"):
        m = re.search(r"\*\*[^*\n]*拼圖[^*\n]*\*\*", line)
        if m:
            label_counts[m.group(0)] = label_counts.get(m.group(0), 0) + 1

check("只改到 6 期變體", sorted(changed) == sorted(VARIANTS), str(sorted(changed)))
check("其他 24 期一字不變", unchanged_ok == 24, str(unchanged_ok))
check("清兩次和清一次相同（30 期）", idem_ok == 30, str(idem_ok))
check("官網、Threads 抽到的內容清理前後相同（30 期）", extract_ok == 30, str(extract_ok))
check("必要欄位檢查都找得到缺失拼圖（30 期）", marker_ok == 30, str(marker_ok))
check("清理後 30 期的標籤全部是標準寫法", label_counts == {STD: 30}, str(label_counts))

# 英文版也靠「拼圖」加冒號抽內容
import english_edition as ee  # noqa: E402
pat = ee.ZH_FIELD_PATTERNS["nobody_explained"]


def en_extract(report):
    m = re.search(pat, report)
    return m.group(1).strip() if m else None


same = sum(en_extract(e["report"]) == en_extract(fx.sanitize_report(e["report"])) for e in history)
check("英文版抽到的內容清理前後相同（30 期）", same == 30, str(same))

print("\n=== 二、其他寫法 ===")
CASES = [
    ("半形括號", "- **🧩 各陣營都沒講的缺失拼圖(事實基準線)**：內容", "- " + STD + "：內容"),
    ("少了 emoji", "- **各陣營都沒講的「缺失拼圖」**：內容", "- " + STD + "：內容"),
    ("只有「缺失拼圖」", "- **🧩 各陣營都沒講的「缺失拼圖」**：內容", "- " + STD + "：內容"),
    ("標準寫法不變", "- " + STD + "：內容", "- " + STD + "：內容"),
    ("冒號在粗體裡：不改（改了會弄丟冒號）", "- **🧩 各陣營都沒講的設施拼圖：**內容", "- **🧩 各陣營都沒講的設施拼圖：**內容"),
    ("沒有粗體的正文：不改", "各陣營都沒講的設施拼圖其實很多", "各陣營都沒講的設施拼圖其實很多"),
    ("插字太長（超過 16 字）：不改", "- **🧩 各陣營都沒講的一二三四五六七八九十一二三四五六七拼圖**：內容",
     "- **🧩 各陣營都沒講的一二三四五六七八九十一二三四五六七拼圖**：內容"),
    ("別的欄位不受影響", "- **🛡️ 消息可靠度評分**：80 分", "- **🛡️ 消息可靠度評分**：80 分"),
]
for name, src, want in CASES:
    got = fx.fix_leaks_and_labels(src)
    check(name, got == want, "" if got == want else f"得到 {got!r}")

ok = all(results)
print(f"\n=== 結果：{sum(results)}/{len(results)} 通過 ===")
sys.exit(0 if ok else 1)
