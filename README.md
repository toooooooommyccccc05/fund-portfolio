# 貝萊德基金投資配置查詢

這個 repo 會用 GitHub Actions **每週一早上 07:17（台灣時間）自動抓資料**，產生 Excel／CSV，並發布成一個網站，
任何人打開網址就能下載最新版、瀏覽每檔基金的配置（本基金／參考指標／加減碼）與前十大持股，也能下載歷史版本。

- 資料來源：BlackRock 香港站（有參考指標與加減碼）
- 基金範圍：台灣有銷售的 A2 USD 級別（約 50 檔，可改）

## 第一次設定（約 3 分鐘）

1. 把這個資料夾推上 GitHub（新建一個 repo，例如 `blackrock-funds`）。
2. repo 的 **Settings → Pages → Build and deployment → Source** 選 **GitHub Actions**。
3. **Actions** 分頁 → 左邊選「更新基金資料」→ **Run workflow**。
4. 跑完後網站在 `https://<你的帳號>.github.io/<repo 名稱>/`。

> 免費帳號的 GitHub Pages 需要 repo 是 **public**；private repo 要 GitHub Pro 以上。

## 平常怎麼用

| 想做的事 | 做法 |
|---|---|
| 下載最新資料 | 打開網站，按「下載 Excel」或「下載 CSV（zip）」 |
| 立刻更新一次 | Actions → 更新基金資料 → Run workflow（可填級別，例如 `all` 抓全部級別） |
| 只改版面、不重抓 | 改 `tools/build_site.py` 推上來，「快速發布」會自動用現有資料重建網頁 |
| 改自動更新頻率 | 改 `.github/workflows/update.yml` 的 `cron`（UTC 時間） |
| 改抓取範圍、延遲 | 改 `config.py`（說明在檔案內） |

## 如果 GitHub Actions 被 BlackRock 擋下

BlackRock 網站有 Akamai 防機器人機制，雲端主機的 IP 有可能被擋。workflow 會先用 requests，被擋時自動改用
Playwright（真的瀏覽器）再試一次；兩種都失敗、或成功檔數比上次少 20% 以上時，網站會**沿用上次成功的資料**。

這時可以在自己電腦跑完再推上來，「快速發布」會自動重建網站：

```bash
pip install -r requirements.txt
python main.py --force --out output
python tools/collect.py output data
git add data && git commit -m "更新基金資料" && git push
```

## 檔案結構

```
main.py / fetch.py / parse.py / report.py / config.py   爬蟲（與原專案相同）
tools/collect.py       把 output/ 的 Excel、CSV 整理進 data/（保留最近 26 次）
tools/build_site.py    用 data/ 產生網站（docs/index.html）
data/                  已發布的資料檔與 runs.json（版本紀錄）
docs/                  GitHub Pages 網站內容（自動產生）
.github/workflows/update.yml   更新基金資料：排程抓資料 → commit → 發布 GitHub Pages
.github/workflows/publish.yml  快速發布：不抓資料，只重建網頁
```

非貝萊德官方網站，資料由程式自動整理，不構成投資建議；請以 BlackRock 官方公布為準。
