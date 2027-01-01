# Macau Transit Data · 澳門交通開放資料

澳泊 ParkGo 的公共交通資料整合入口，涵蓋巴士、輕軌、路線幾何及已公開的 ETA 資產。

**自家資料網域：** `data.macauparkgo.com`（GitHub Pages 正簽發 HTTPS 憑證，驗收後啟用正式 HTTPS）；原有入口保持相容。

> 這是公開交通資料與澳泊衍生資料的整合鏡像，不是政府或官方 GTFS Feed。遷移期間，既有資料庫、App 及 API 照常運作。

## 目錄

| 路徑（gh-pages／網站） | 來源及用途 |
|---|---|
| `bus-stops.json`、`route-metadata.json`、`route-stops.json`、`operators.json` | 已上線巴士靜態目錄 |
| `route_polylines.json`、`official-geometry-manifest.json` | 已上線路線幾何 |
| `lrt/` | 輕軌官方公布時刻表衍生資料與清單 |
| `models/`、`road-eta/`、`corridor-baseline/` | 已公開模型及道路 ETA 資產 |
| `sources/dsat/` | 已固定歷史來源的四份站點、路線、營運商 JSON 與兩份 DSAT CSV（2026-09-16） |
| `sources/bus-catalogue/` | 舊 bus-data main 分支的五份公開目錄／時間 JSON |
| `_mirror-manifest.json` | 每個來源的 commit、Git blob SHA、SHA-256、檔案大小；可驗證資料來源與一致性 |

`main` 保留鏡像維護程式，`gh-pages` 保留已驗證的公開資料。本庫 main 的 source-data/dsat 保存六份歷史公開來源資料及 SNAPSHOT.json，記錄 Git commit、blob SHA 與 SHA-256。這六份資料固定於 2026-09-16 的歷史 commit，不宣稱為現時車站或路線資料，不會每次連線舊庫，也不能覆蓋網站根目錄的現役版本。刻意排除舊 `raw_logs/`、`deep_scan/`、Colab 研究筆記及私人採集資料。

## 舊入口相容

| 歷史來源 | 狀態 |
|---|---|
| [ChiHin-Lio/macau-bus-data (gh-pages)](https://chihin-lio.github.io/macau-bus-data/) | 繼續作現有已發佈 App／Worker 相容入口 |
| [ChiHin-Lio/macau-gtfs-data](https://github.com/ChiHin-Lio/macau-gtfs-data) | 歷史來源已封存；舊 raw URL 保留唯讀，已核對 HTTPS 及檔案雜湊 |
| [ChiHin-Lio/ParkGo](https://github.com/ChiHin-Lio/ParkGo) | 現有上游發佈工作流維持不變 |

本庫每半小時只讀取既有 bus-data 公共來源，另驗證本庫固定的歷史 DSAT 來源，不再依賴舊 GTFS 庫網絡存取；在排程或手動觸發時，核對完整 Git tree、逐檔 Git blob SHA、JSON 格式並生成 SHA-256 清單；成功後才推送 `gh-pages`、發佈網站。未經驗證的路徑、新資料類別或缺檔會中止發佈，保留上次有效版本。資料與線上清單無變化時，排程和手動觸發均不重複提交／部署；需要重發同一版本時才啟用手動 `force_redeploy`。Repo 內 GitHub token 只需本庫權限，不需要任何舊庫或 VPS 的金鑰。Pages 失敗時下次排程可重試；線上 manifest 僅接受正常 TLS 驗證及 HTTPS 最終網址，待自訂域名 SSL 生效前不宣稱已驗證 HTTPS。現行巴士資料來源及其 CDN 保持更新；歷史來源已改為唯讀封存。

## 維護守則

新增已公開模型、版本化幾何、輕軌等檔案可沿用現有前綴，毋須逐個版本修改。新增根目錄資料類別、資料格式或來源資料路徑，先核實確實公開且有必要，才修改 `scripts/mirror_public_data.py` 中對應 `ROOT_JSON`／`SAFE_DIRS`／來源檔案清單，並加入測試。即使位於允許前綴，帶 raw/logs/private/credentials 等標記的路徑仍禁止自動發佈。禁止把研究或原始採集紀錄放入公開分支。

    python3 -m unittest discover -s scripts -p 'test_*.py'

## 遷移規則

1. 現有根目錄檔案與舊 CDN 保持逐位元一致。逐個 App、Worker、MCP、CI 更新入口及驗收；舊入口作兼容後備。
2. `road-runtime-manifest.json` 目前包含五個歷史 CDN 絕對網址，保持原始檔案及雜湊，未完成 consumer 移轉前不偷偷重寫。
3. 已安裝舊版本依賴固定 URL，禁止單靠 repo 改名、GitHub redirect 或 archive 假定 Pages 轉址成立。
4. 未完成雙入口驗收前，舊倉庫保持原狀；未來正式切換出版方向時，保留相容鏡像與回退方案。歷史來源已解除鏡像網絡依賴並驗證既有 raw URL；原始採集紀錄未遷移至本公開庫。現行巴士 CDN 必須持續可寫，直至所有仍支援的舊客戶端和發佈者完成遷移。

來源內容沿用原有資料庫及各自標註的來源、權利和限制；此鏡像不新增第三方資產授權主張。
