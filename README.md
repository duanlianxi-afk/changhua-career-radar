# 職缺雷達：公開分享版（可接 GitHub 自動部署）

資料基準：2026/12/22。此專案 **只包含公開職缺，不包含個人投遞、面試、錄取、私人備註**。

## 能做什麼
- 已上線的公開網站持續使用同一個 Vercel 專案網址（前提是把這份 repo 接到原有專案，而不是新建另一個 Vercel 專案）。
- 編輯 `curated_jobs.json` 後，執行 `python scripts/sync.py --offline` 可更新網頁的 `jobs.json`；GitHub push 後 Vercel 會重部署。
- GitHub Actions 每天台灣時間約09:27執行一次同步；更新 `sync_status.json`，並嘗試讀取行政院人事行政總處官方開放資料。來源接口失敗時不刪除既有職缺。
- 只有能被辨識且有明確獨立 HTTPS 公告連結的官方資料，才會以「自動匯入、資格尚未人工核實」標示新增。若來源格式異動或未提供精確連結，不會擅自新增。
- 前端依使用者開啟時間自動隱藏已截止職缺（仍可切換顯示），不必每天重新發布。

## 重要限制
**不是完整的全縣自動爬蟲**。事求人開放資料不一定涵蓋各鄉鎮的約用、學校、社區大學、民間職缺；來源是否可從 GitHub Actions 伺服器存取與其 XML 欄位格式，尚未在連線環境實測。不可能承諾每天自動找到所有新職缺。若要做到完整查核，需再接入已核實合法且穩定的其他來源，並有人定期檢查。

`sync_status.json` 代表工作流程查核的狀態，**不等於每一個職缺都再次核實**。頁面顯示「資料基準日」和「來源查核日」以避免誤導。

## 上線至你已認領的既有 Vercel 專案（保留網址）
1. 建立 GitHub Repository，例如 `public-job-radar`；上傳 ZIP 解壓後的全部檔案（包含 `.github/workflows`）。請勿把私人履歷／投遞紀錄放到 repo。
2. 到 **Vercel Dashboard → 原本認領的專案 → Settings → Git**，將這個 GitHub repository 連到 **原本的專案**。不要按 New Project，以免產生不同網址。
3. Vercel Framework Preset 設 **Other**、Root Directory 設根目錄 `./`；本站直接以 `index.html`、`jobs.json`、`sync_status.json` 作為靜態資源，無需 build command。
4. 到 GitHub → repository → Actions，打開「每日職缺雷達更新」→ Run workflow，確認有成功執行與 commits。GitHub 機器人寫入 `jobs.json`、`sync_status.json` 時，Vercel 會根據主分支的 push 重部署。
5. 進入原網址，確認有出現「來源查核」日期，並核對至少一筆職缺可點到原始公告。
6. 日後若要人工新增／更新職缺：編輯 `curated_jobs.json`，再 Run workflow；資料檔變更後會觸發正式部署。不要直接改 `jobs.json`：它是生成檔，會被覆蓋。

如果 GitHub 設了分支保護阻止機器人 commit，須改用 PR 審核或授權 workflow 寫入；**不要為方便而關閉必要安全設定**。

## 自行測試
```bash
python -m unittest discover -s tests -v
python scripts/sync.py --offline
```

資料來源：<https://data.gov.tw/dataset/7229>（事求人開放資料）；<https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax>；<https://vercel.com/docs/git/vercel-for-github>。


## 2026-12-22 修正：官方資料 0 筆匯入

先前程式規定每筆都要提供「單筆公告 HTTPS 連結」，但人事總處開放資料欄位未保證有這個欄位。修正版改為在地區、期限可判定的條件下，將職缺以「官方開放資料自動整理、待核實」列示。沒有單筆連結時使用**官方事求人搜尋首頁**（非單筆連結），用戶必須用機關、職稱搜尋核對，不代表已符合個人應徵資格。

`sync_status.json` 新增 `feedMatched` 表示本次符合匯入條件的來源筆數；`newImported` 表示相對於前一次檔案真正新增的筆數；不再把每日重抓的職缺都算新職缺。無論來源暫時失敗與否，都保留舊紀錄供到期自動隱藏。

更新方式：解壓縮本包、將 `scripts/sync.py`、`index.html`、`tests/test_sync.py`、`README.md` 更新到同一 GitHub 儲存庫，再到 Actions 執行「每日職缺雷達更新」測試。請勿將私人的投遞紀錄放入公開 repo。
