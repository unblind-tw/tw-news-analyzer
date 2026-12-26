# -*- coding: utf-8 -*-
"""合併前的獨立審查關卡：PR 內文要有「## 獨立審查」，寫明審查過的 commit 就是目前這一版、結果通過。
自動合併流程（claude_automerge.yml）使用；只改一般說明文件（*.md）的 PR 不用審查，但 Claude 會照著做的規則檔要審。

環境變數：PR_BODY（PR 內文）、HEAD_SHA（PR 最新 commit）、CHANGED（改動的檔案，一行一個）
這一關只確認有照流程做；審查由另一個 Claude 執行 /code-review，結果由開 PR 的 Claude 填，不是完全獨立的把關。
"""
import os
import re
import sys

TEMPLATE = """## 獨立審查
- 審查方式：/code-review medium
- 審查 commit：（目前這一版的 commit，至少 7 碼）
- 結果：（通過／未通過）
- 發現與處理：（列出每個發現怎麼處理；沒有就寫「沒有發現」）"""

# Claude 會照著做的規則檔：改它等於改規則，要審查
RULE_FILES = ("CLAUDE.md", "REVIEW.md", "SKILL.md")


def needs_review(changed):
    files = [f.strip() for f in changed if f.strip()]
    return not files or any(not f.endswith(".md") or f.split("/")[-1] in RULE_FILES or f.startswith(".claude/") for f in files)


def problems(body, head_sha):
    """回傳缺了什麼；空清單＝通過。"""
    body = re.sub(r"<!--[\s\S]*?-->", "", (body or "").replace("\r\n", "\n"))
    m = re.search(r"^##\s*獨立審查\s*$([\s\S]*?)(?=^##\s|\Z)", body, re.M)
    if not m:
        return ["PR 內文沒有「## 獨立審查」這一段"]
    sec, out = m.group(1), []

    def field(name):
        mm = re.search(r"^\s*[-*]\s*" + name + r"[：:][ \t]*(.*)$", sec, re.M)
        return mm.group(1).strip().strip("`") if mm else ""

    def block(name):
        """欄位同一行加上底下縮排的清單。"""
        mm = re.search(r"^[-*]\s*" + name + r"[：:][ \t]*(.*(?:\n(?:[ \t]+\S.*|[ \t]*(?=\n[ \t]+\S)))*)", sec, re.M)
        return mm.group(1).strip() if mm else ""

    sha = field("審查 commit").lower()
    if not re.fullmatch(r"[0-9a-f]{7,40}", sha):
        out.append("「審查 commit」要寫 7 碼以上的 commit")
    elif not (head_sha or "").lower().startswith(sha):
        out.append(f"審查的是 {sha[:7]}，但目前這一版是 {(head_sha or '')[:7]}；改過之後要重新審查")
    if field("結果") != "通過":
        out.append("「結果」要是「通過」")
    if not field("審查方式"):
        out.append("缺「審查方式」")
    found = block("發現與處理")
    if not found or found.startswith("（列出每個發現"):
        out.append("缺「發現與處理」")
    return out


def main():
    if not needs_review(os.environ.get("CHANGED", "").splitlines()):
        print("只改說明文件，不用審查")
        return 0
    bad = problems(os.environ.get("PR_BODY", ""), os.environ.get("HEAD_SHA", ""))
    if not bad:
        print("✅ 獨立審查已完成")
        return 0
    for b in bad:
        print(f"::error::{b}")
    print("請在 PR 內文加上：\n" + TEMPLATE)
    return 1


if __name__ == "__main__":
    sys.exit(main())
