# US CFTC TFF V16 | GitHub Pages

1. 建立公開 GitHub repository `cftc-tff-dashboard`，預設分支 main。
2. 將此 ZIP 解壓後的所有檔案（含隱藏 `.github` 目錄）放入 repository 根目錄。
3. Settings → Pages → Build and deployment → Source → GitHub Actions。
4. Actions → Update CFTC and deploy Pages → Run workflow → main → Run workflow。
5. 部署成功後，Settings → Pages 顯示正式網站網址。

台灣時間 08:30、15:30、18:30、22:30 排程（UTC 00:30、07:30、10:30、14:30）；GitHub 排程可能延遲，公開 repo 長期無活動可能停用排程。

資料：CFTC 官方 TFF Futures Only 最近三年；最近 90 天有效商品目錄；Yahoo Finance 價格與日圓 FRED 備援。所有資料均由 Actions 生成，瀏覽器只讀取靜態 JSON。CFTC 主下載失敗則 workflow 失敗，不部署空資料；價格錯誤另行記錄，仍可顯示持倉。完整市場 ZIP 包含 CSV / Excel，選定圖表可另外下載離線 HTML。ETF 流量 CSV 只在本機瀏覽器處理，不進入全市場下載包。ICI 選配功能未移植。週淨變化只在前後相隔七天時計算，避免跨缺週誤稱一週變化。沒有對照代碼的市場只顯示 CFTC 資料。

本地：`pip install -r requirements.txt`，`python scripts/update.py`，`python -m http.server 8000 --directory site`，瀏覽 http://localhost:8000。

GitHub Actions 排程及資料來源可用性需首次實際部署驗證。
