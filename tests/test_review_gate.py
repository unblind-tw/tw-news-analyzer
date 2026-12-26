# -*- coding: utf-8 -*-
"""獨立審查關卡（scripts/review_gate.py）的離線測試。"""
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import review_gate as rg  # noqa: E402

results = []


def check(name, cond):
    results.append(bool(cond))
    print(("✅" if cond else "❌"), name)


SHA = "abcdef1234567890abcdef1234567890abcdef12"
OK = f"原因\n\n## 獨立審查\n- 審查方式：/code-review medium\n- 審查 commit：{SHA[:7]}\n- 結果：通過\n- 發現與處理：沒有發現\n\n## 怎麼回復\n- revert"
check("寫齊就通過", rg.problems(OK, SHA) == [])
check("Windows 換行、反引號也通過", rg.problems(OK.replace(SHA[:7], f"`{SHA}`").replace("\n", "\r\n"), SHA) == [])
check("沒有這一段就擋", rg.problems("改了東西", SHA))
check("空內文就擋", rg.problems(None, SHA))
check("審查後又改過就擋", rg.problems(OK, "1" * 40))
check("結果不是通過就擋", rg.problems(OK.replace("結果：通過", "結果：未通過"), SHA))
check("commit 太短就擋", rg.problems(OK.replace(SHA[:7], "abc"), SHA))
check("空的發現欄就擋（不會吃到下一行）", rg.problems(OK.replace("發現與處理：沒有發現", "發現與處理："), SHA))
check("寫在註解裡不算", rg.problems(f"<!--\n{OK}\n-->", SHA))
check("空白範本不會通過", rg.problems(rg.TEMPLATE, SHA))
check("只改 md 不用審查", not rg.needs_review(["CLAUDE.md", "docs/a.md"]))
check("有程式就要審查", rg.needs_review(["CLAUDE.md", "app.py"]) and rg.needs_review([".github/workflows/x.yml"]))
check("讀不到檔案清單時要審查", rg.needs_review([]))
print(f"=== test_review_gate：{sum(results)}/{len(results)} 通過")
sys.exit(0 if all(results) else 1)
