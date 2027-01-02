# CLAUDE.md — tw-news-analyzer（政治解盲 早中晚報與英文版）

這是公開庫。本檔和 PR、commit、流程設定，任何人都看得到：**不要寫帳號、密碼、金鑰、後台網址或內部紀錄**。
內部紀錄、交接單、施工紀錄放私人庫 `unblind-tw/unblind-ops` 的 `docs/`。

## 語言與寫法

- 一律繁體中文。英文術語後面加括號附中文，例如 PR（合併請求）。
- 不確定的事寫「不確定，需要再查證」，不要猜。數字要有出處。

## 這個 repo 有什麼

| 檔案 | 用途 |
|---|---|
| fetch_and_analyze.py | 早中晚報：選題、抓 Google／Bing 新聞、呼叫 Gemini 分析，寫入 news_history.json |
| grounding.py | 出處檢查：報告的數字、職稱、「見○○報導」和本期抓到的資料比對，結果存在每期的 grounding 欄位。本身只記錄；2027-01-02 起由 cite_check.py 拿掉數字、出處對不上的句子 |
| blindspot.py | 盲點對照：把各陣營全部標題分開給 AI，並用程式比對「說某陣營看不到、其實同陣營有報」的句子；抓到就附證據退回重寫一次，仍矛盾只留紀錄（consistency 的 blindspot_left），不自動刪句 |
| evidence.py | 原文根據檢查（2026-12-28 使用者決定「寧可少寫」）：人物發言、引述、出處找不到報導原句就拿掉；結果存在每期的 evidence 欄位。GitHub Variables 設 `EVIDENCE_CHECK`=off 可關閉（沒設定＝開）。試跑（Analysis Diagnose 的 full）會印出每句的原文，並故意改錯幾句看抓不抓得到 |
| cite_check.py | 出處核對（2027-01-02 使用者決定「對不上就擋」）：句子說「某媒體報導某事」，那家要真的有寫；對不上就改引真正有寫的媒體或刪短，仍對不上就拿掉那一句；AI 沒回答的句子照原樣留著並記錄。結果存在每期的 cite_check 欄位。和 evidence.py 共用 `EVIDENCE_CHECK` 開關。試跑會故意引錯媒體看抓不抓得到 |
| news_time.py | 報導時間：Bing 的時間常差 14 小時，改用網頁或 Google 的時間，分不出來標「未知時間」 |
| english_edition.py、glossary_en.json | 英文版：從中文報告產生英文版，寫入 news_history_en.json；glossary 是人名與用詞對照表 |
| media_spectrum.json | 媒體光譜（藍／綠／白／公媒商業），官網、英文版、LINE 機器人共用 |
| app.py | Streamlit 儀表板（官網 /dashboard 嵌入），推到 main 後 Streamlit 會自動更新 |
| threads_post.py、threads_card_template.html | 晚報自動發 Threads（含圖卡） |
| threads_manual.py | Threads 手動貼文（每週幕後文）：官方 API 發主文＋第 2 則，只能手動執行「Threads Manual Post」（dry_run 預設 true）；失敗不重試；紀錄在 **threads-manual 分支**的 manual_posts.json。`python threads_manual.py insights`（「Threads Insights」每週一 10:27）讀晚報和手動貼文的洞察，存到同分支的 insights.json。**Threads 上不再用任何瀏覽器自動化**（使用者 12/13 決定） |
| en_distribution.py | 英文版發送：Bluesky 每期一則、Buttondown 電子報每晚一封、每週追蹤訂閱數和追蹤者數。紀錄寫在 **en-outbox 分支**（posted_en.json、newsletter_en.json、weekly_en.json），不改 main |
| news_history.json、news_history_en.json | **報告資料，機器人每天自動推 3 次，PR 不可以改** |
| archive/ | 每期報告的永久封存（archive/YYYYMM/<id>.json＋archive/index.json），機器人每期自動寫入；官網單期報告頁 /r/<id> 和網站地圖讀這裡。**PR 一般不要改**（12/10 第一次從 git 歷史補齊，用 scripts/backfill_archive.py） |
| tests/ | 離線測試；tests/data 是固定的資料快照 |
| .claude/skills/verify/ | 驗收技能：報告和程式怎樣才算合格、怎麼實測 |
| .github/workflows/ | auto_news（早中晚報）、english_distribution（早中晚報跑完後接著發英文版）、english_weekly（每週一 10:17 追蹤）、threads_manual（手動貼文）、threads_insights（每週一 10:27 讀 Threads 成效）、analysis_diagnose（手動診斷）、claude_automerge、claude_autorevert 等 |

## 開關（GitHub Variables，不在程式裡）

- `ENGLISH_EDITION`：off／preview／on。目前 preview（只產檔、不發布）。
- `ENGLISH_REVIEW`：沒設定＝AI 對照檢查開啟；off 關閉。
- `THREADS_AUTOPOST`：off／preview／on。目前 on（晚報自動發）。
- `BLUESKY_AUTOPOST`：off／preview／on。**沒設定＝on**（英文版正式公開後：每期真的發一則）。preview＝只產生草稿、不發文。
- `EN_NEWSLETTER`：off／preview／on。**沒設定＝on**（每晚真的寄給訂閱者）。preview＝只建草稿、不寄出。
- 這兩個是對外發布：2026-12-10 使用者同意試跑達標當天改成 on（正式公開）；2026-12-16 英文版 v5.5 三期抽查達標後上線。之後要暫停就把 Variables 設 off。
- en-outbox 分支在公開庫，任何人都看得到（貼文草稿、信件主旨、訂閱數）。不要在紀錄裡寫帳號名稱、金鑰或後台網址。

## 工作規則（全自動上線）

使用者 2026-12-09 決定：Claude 改程式後**自己合併、全自動上線**，不等使用者按合併。為了安全，一律照下面的流程：

1. **開分支**：分支名稱一定要 `claude/` 開頭，例如 `claude/en-v5.2`。不要直接推 main。
2. **改完先跑測試**：`python tests/run_tests.py`，全部通過才推。
   - 改了行為，就補測試或更新測試；不可以為了讓測試通過而刪掉檢查。
   - 需要真實網路或 Gemini 的驗證，用 Actions 的 **Analysis Diagnose**（手動執行）：抓取診斷、`--check-entry`、`--dry-run`、英文版 `--entry ID --dry-run`。
3. **開 PR 到 main，先開草稿**：標題寫清楚改了什麼；內文寫原因、測試結果、怎麼回復。
   - **獨立審查**：另一個 Claude（獨立上下文）跑 `/code-review medium <PR 編號>`，規則見 REVIEW.md。確定的錯誤要修；修完的新版本要再審一次。
   - 內文加「## 獨立審查」（格式見 `scripts/review_gate.py`），寫目前這一版的 commit，再轉成正式 PR。沒寫、沒通過、或審完又改過，自動合併會擋下。
   - 只改一般 `*.md` 不用審查；CLAUDE.md、REVIEW.md、`.claude/` 是規則，要審。省用量：小改動用 `low`。
4. **自動合併**（claude_automerge.yml 負責，不用手動合併）：
   - 只處理同一個 repo、`claude/` 開頭、非草稿的 PR。
   - 改到根目錄的 news_history.json 或 news_history_en.json 就擋下。
   - 獨立審查和測試都過才合併；避開報告產生時段（台灣時間 07:35–08:25、11:35–12:50、18:35–19:25），也會等正在跑的早中晚報結束。
   - 用 squash 合併，commit 標題開頭是 `claude-automerge:`，並打 tag `vYYYYMMDD-N`。
5. **自動還原**（claude_autorevert.yml）：合併後 24 小時內，早中晚報流程失敗、而且合併後還沒成功跑過，就自動還原最近一次 `claude-automerge:` 的合併，commit 標題開頭是 `claude-autorevert:`。
6. **版本**：檔名固定，不加日期版號；版本靠 commit 訊息和 tag。
7. **紀錄**：每次上線把施工紀錄寫到 unblind-ops 的 `docs/`，並通知使用者改了什麼、測試結果、怎麼回復。

## 注意

- 機器人推資料時會 `git pull --rebase`，所以合併不會讓它推送失敗；但正在跑的那一期用的是舊程式。
- 金鑰、權杖只放在 GitHub Secrets；Claude 不輸入、不讀取、不經手。
- 英文版改 `on`（公開發布）、Threads 開關，屬於對外發布的變更；照使用者決定可以自動做，但改之前要在紀錄中寫明原因。
