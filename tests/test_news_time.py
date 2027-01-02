# -*- coding: utf-8 -*-
"""報導時間校正（news_time.py）離線測試。實例來自 2027-01-02 稽核。
用法：python tests/run_tests.py；或 python tests/test_news_time.py <程式資料夾> <資料資料夾>"""
import os
import sys
from datetime import datetime

SRC = sys.argv[1]
os.environ.pop("GEMINI_API_KEY", None)
os.environ.pop("GITHUB_STEP_SUMMARY", None)
sys.path.insert(0, SRC)
import fetch_and_analyze as fx  # noqa: E402
import news_time as nt  # noqa: E402

results = []


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(("✅" if cond else "❌"), name, detail if not cond else "")


def ts(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=nt.TW_TZ).timestamp()


def art(when, frm="bing", title="批賴總統元旦談話無反省 陳以信：享前人成果", url="https://a.tw/1"):
    return {"title": title, "time_str": when, "timestamp": ts(when), "time_from": frm, "direct_url": url, "source": "x"}


NOW = ts("2027-01-01 11:45")


def run(arts, pages=None, now=NOW):
    return nt.correct(arts, pages or {}, now, fx.title_key), [a["time_str"] for a in arts]


print("=== 一、讀網頁的發布時間 ===")
want = ts("2027-01-01 10:31")
for s in ("2027-01-01T10:31:00+08:00", "2027-01-01T10:31:00+0800", "2027-01-01T02:31:00Z", "2027-01-01T02:31:00.000Z",
          "2027/01/01 10:31", "2027-01-01 10:31:00"):
    check(f"格式 {s}", nt.parse_page_time(s) == (want, s.endswith("Z")))
for s in ("2027-01-01", "", None, "昨天", "2027-13-01 10:31", "2027-01-01T25:31:00Z", "2027-01-01T00:00:00Z", "2027-01-01T00:00:00+08:00"):
    check(f"不能用的時間 {s!r}", nt.parse_page_time(s) == (0, False))
check("meta", nt.page_time('<meta property="article:published_time" content="2027-01-01T10:31:00+08:00">')[0] == want)
check("meta 屬性順序相反", nt.page_time('<meta content="2027-01-01T10:31:00+08:00" name="pubdate"/>')[0] == want)
check("不拿修改時間", nt.page_time('<meta property="article:modified_time" content="2027-01-01T10:31:00+08:00">') == (0, False))
check("JSON-LD", nt.page_time('{"datePublished": "2027-01-01T10:31:00+08:00"}')[0] == want)
check("JSON-LD 斜線跳脫", nt.page_time('{"datePublished":"2027\\/01\\/01 10:31"}')[0] == want)
check("沒有時間", nt.page_time("<p>x</p>") == nt.page_time(None) == (0, False))

print("=== 二、校正 ===")
s, t = run([art("2026-12-31 20:31")], {"https://a.tw/1": (want, False)})
check("有網頁時間就用網頁的", t == ["2027-01-01 10:31"] and s["page"] == 1, t)
s, t = run([art("2026-12-31 20:31")], {"https://a.tw/1": (want + 8 * 3600, True)})
check("網站把台灣時間標成 UTC：減 8 小時對得上才改", t == ["2027-01-01 10:31"], t)
s, t = run([art("2026-12-31 20:31")], {"https://a.tw/1": (NOW + 86400, False)})
check("網頁時間在未來不採用", t == [nt.UNKNOWN], t)
s, t = run([art("2026-12-31 20:31"), art("2027-01-01 10:31", "google")])
check("同標題的 Google 報導剛好晚 14 小時", t[0] == "2027-01-01 10:31" and s["shifted"] == 1, t)
s, t = run([art("2026-12-31 20:31", title=""), art("2027-01-01 10:31", "google", title="")])
check("沒有標題不能拿來對", t[0] == nt.UNKNOWN, t)
s, t = run([art("2027-01-01 10:31")])
check("加 14 小時會變未來，原本就是對的", t == ["2027-01-01 10:31"] and s["kept"] == 1, t)
s, t = run([art("2026-12-31 20:31")])
check("分不出來標未知時間", t == [nt.UNKNOWN] and s["unknown"] == 1, t)
s, t = run([art("2027-01-01 00:00")])
check("00:00 是預設值，標未知時間", t == [nt.UNKNOWN], t)
for name, page in (("沒填的預設值 0001-01-01", nt.parse_page_time("0001-01-01T00:00:00")), ("好幾年前的日期", (ts("2019-05-01 10:00"), False)),
                   ("網頁只填日期（0 點）", (ts("2027-01-01 00:00"), False))):
    s, t = run([art("2026-12-31 20:31")], {"https://a.tw/1": page})
    check(f"網頁時間不能用：{name}", t == [nt.UNKNOWN] and s["page"] == 0, t)
s, t = run([art("2027-01-01 00:00")], {"https://a.tw/1": (ts("2027-01-01 08:10"), False)})
check("網頁寫明台灣時間就不減 8 小時", t == ["2027-01-01 08:10"], t)
s, t = run([art("2027-01-01 00:00")], {"https://a.tw/1": (ts("2027-01-01 08:10"), True)})
check("RSS 是 0 點預設值，不拿來對 8 小時", t == ["2027-01-01 08:10"], t)
a = art("2026-12-31 19:20", "google")
s, t = run([a], {"https://a.tw/1": (want, False)})
check("Google 的時間不動", t == ["2026-12-31 19:20"] and sum(s.values()) == 0, t)

print("=== 三、接到抓取流程 ===")
fx.fetch_page_excerpt = lambda url: (fx.PAGE_TIMES.update({url: (want, False)}) or "內文" * 60, "page", "ok")
arts = [dict(art("2026-12-31 20:31"), source="聯合新聞網", bias_tag="", snippet="")]
ex = fx.enrich_cross_camp_excerpts(arts)
check("報導和摘錄都用校正後的時間", arts[0]["time_str"] == ex[0]["time_str"] == "2027-01-01 10:31", (arts, ex))
check("統計寫進 fetch_stats", fx.FETCH_STATS["bing_time"]["page"] == 1)

real, nt.correct = nt.correct, lambda *a: 1 / 0
arts = [dict(art("2026-12-31 20:31"), source="聯合新聞網", bias_tag="", snippet="")]
check("校正出錯時照原時間繼續", len(fx.enrich_cross_camp_excerpts(arts)) == 1 and "error" in fx.FETCH_STATS["bing_time"])
nt.correct = real
import english_edition as en  # noqa: E402
check("英文版：未知時間不排前面", sorted(["a", "b"], key=lambda k: en._known_time({"time_str": {"a": nt.UNKNOWN, "b": "2027-01-01 10:00"}[k]}),
                                  reverse=True) == ["b", "a"])

print("=== 四、提示詞的日期換算 ===")
note = nt.date_note(datetime(2027, 1, 2))
check("寫出今天和民國年", "2027 年 1 月 2 日（民國 116 年）" in note, note)
src = open(os.path.join(SRC, "fetch_and_analyze.py"), encoding="utf-8").read()
check("提示詞有放日期換算", "{news_time.date_note(started_tw)}" in src)

print(f"\n通過 {sum(results)}／{len(results)}")
sys.exit(0 if all(results) else 1)
