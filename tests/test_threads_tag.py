# -*- coding: utf-8 -*-
"""Threads 晚報主題標籤輪流測試（《程式維護交接單20261210v3》第三節）。
用法：python tests/run_tests.py；或 python tests/test_threads_tag.py <程式資料夾> <資料資料夾>
不連 Threads：只測標籤怎麼選、posted.json 每筆記了什麼。"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

SRC, DATA = sys.argv[1], sys.argv[2]
for k in ("THREADS_AUTOPOST", "THREADS_ACCESS_TOKEN", "GITHUB_STEP_SUMMARY"):
    os.environ.pop(k, None)
sys.path.insert(0, SRC)
import threads_post as tp  # noqa: E402

results = []


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(("✅" if cond else "❌"), name, detail)


history = {e["id"]: e for e in json.load(open(os.path.join(DATA, "news_history.json"), encoding="utf-8"))}
f09 = tp.extract_fields(history["20261209_1845"])   # 12/9 晚報：奇數日
f08 = tp.extract_fields(history["20261208_1845"])   # 12/8 晚報：偶數日
check("快照裡 12/9、12/8 晚報都抽得到重點", bool(f09 and f08))

tag, group = tp.ab_topic_tag(f09)
check("奇數日（12/9）用當期議題", (tag, group) == (tp.topic_tag_of(f09["topic"]), "topic"), f"{tag} {group}")
tag, group = tp.ab_topic_tag(f08)
check("偶數日（12/8）用「政治」", (tag, group) == ("政治", "broad"), f"{tag} {group}")

TW = timezone(timedelta(hours=8))
check("報告沒有日期時，用今天（台北）判斷：12/10 → 政治",
      tp.ab_topic_tag({"topic": "立委補選", "date": ""}, now=datetime(2026, 12, 10, 18, 50, tzinfo=TW)) == ("政治", "broad"))
check("報告沒有日期時：12/11 → 當期議題",
      tp.ab_topic_tag({"topic": "立委補選", "date": ""}, now=datetime(2026, 12, 11, 18, 50, tzinfo=TW)) == ("立委補選", "topic"))
check("月底 31 日（奇數）→ 當期議題、1 日（奇數）→ 當期議題",
      tp.ab_topic_tag({"topic": "財劃法 協商", "date": "2026/12/31"})[1] == "topic"
      and tp.ab_topic_tag({"topic": "財劃法 協商", "date": "2027/01/01"})[1] == "topic")
check("「政治」符合 Threads 話題標籤規則（1–50 字、沒有 . & #）", tp.topic_tag_of("政治") == "政治")

rec = tp.posted_record(f09, "m1", "https://www.threads.com/@unblindnews/post/x", "立委補選", "topic",
                       "https://raw.githubusercontent.com/o/r/abc/card_20261209_1845.png",
                       now=datetime(2026, 12, 9, 18, 52, tzinfo=TW))
check("posted.json 每筆多記 topic_tag、tag_group、card_url",
      rec["topic_tag"] == "立委補選" and rec["tag_group"] == "topic" and rec["card_url"].endswith("card_20261209_1845.png")
      and rec["id"] == "20261209_1845" and rec["posted_at"] == "2026-12-09 18:52", json.dumps(rec, ensure_ascii=False))

src = open(os.path.join(SRC, "threads_post.py"), encoding="utf-8").read()
check("發文用的是輪流標籤（不是直接用 topic_tag_of）", "tag, tag_group = ab_topic_tag(fields)" in src
      and "topic_tag=tag" in src and "posted_record(fields, media_id, permalink, tag, tag_group, image_url)" in src)

print(f"\n=== 結果：{sum(results)}/{len(results)} 通過 ===")
sys.exit(0 if all(results) else 1)
