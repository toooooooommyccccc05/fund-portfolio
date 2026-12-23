# 貝萊德基金投資配置查詢

網站：https://toooooooommyccccc05.github.io/fund-portfolio/

每週一早上約 7:17（台灣時間）自動抓 BlackRock 香港站，產生 Excel、CSV 與網頁：每檔基金的配置（本基金／參考指標／加減碼）與前十大持股。
範圍是台灣有銷售的 A2 USD 級別，約 50 檔。

非貝萊德官方網站，不構成投資建議；請以 BlackRock 官方公布為準。

## 交接急救手冊

**平常不需要做任何事。** 有異常時會自動開一張 GitHub Issue「資料更新異常，需要處理」，恢復後自動關閉。
網頁右上方的徽章也看得到：🟢 資料正常、🟡 沿用舊資料、🔴 已經超過 10 天沒更新。

**資料抓錯時不會蓋掉舊資料**，網站會維持上一版，所以不必急著處理。

**兩個網站會互相監看。** 其中一個的排程整個停掉時，它自己不會發通知，所以由另一個網站開 Issue「另一個網站很久沒更新，需要處理」。

### 第一步：重跑一次

1. 打開本專案的 **Actions** 分頁
2. 左邊點「**更新基金資料**」
3. 右邊按 **Run workflow** → 再按綠色的 **Run workflow**
4. 約 5 分鐘後，看 Issue 有沒有自動關閉

### 第二步：看到什麼、怎麼處理

| Issue 寫的 | 代表什麼 | 怎麼處理 |
|---|---|---|
| 沒有抓到資料 | 被網站擋下、連不上，或基金清單換網址 | 隔天再跑。連續兩週都這樣，就照下面「在自己電腦跑」。電腦上也失敗，代表網址改了：改 `config.py` 的 `FUND_LIST_URLS` |
| 成功檔數由 X 變成 Y、配置總筆數變少 | 基金下架，或頁面改版 | 到官網數一下。**真的變少**：Run workflow 時勾選「放行」。**沒有變少**：頁面改版，見第三步 |
| 成功檔數逐漸減少 | 每週少一點，90 天內累計少超過 10% | 同上一列；放行後會重新起算 |
| 配置／參考指標／前十大持股變成空白 | 官網改了頁面結構 | 見第三步 |
| 少了部分配置種類 | 官網拿掉某種配置，或改版 | 打開官網任一檔基金確認。官網真的拿掉了就放行，否則見第三步 |
| 資料日期倒退 | 官網回傳舊資料 | 隔天再跑 |
| 配置資料日超過 100 天 | 官網很久沒更新，或日期抓錯 | 打開官網比對日期 |
| 另一個網站很久沒更新 | 兩個網站每天互相監看；對方的排程停了，或網站打不開 | 到**對方**專案的 Actions →「更新基金資料」。看到 disabled 就按 **Enable workflow**，再按 Run workflow |
| 這次更新沒有完成 | 程式中途停止，網站維持原樣 | 點 Issue 裡的執行紀錄，看第一個紅色 ✗。`pip`、`playwright`、`deploy` 多半重跑就好；`test_gate.py` 失敗代表程式被改壞，到檔案的 History 還原 |

### 第三步：官網改版，需要改程式

都在 `parse.py`，把 Issue 內容、下面對應的函式與任一檔基金的網址交給工程師或 AI 工具處理：

| 壞掉的部分 | 函式 | 靠什麼找到資料 |
|---|---|---|
| 基金清單 | `parse_fund_list` | JSON 欄位名稱 |
| 配置、參考指標、加減碼 | `parse_exposures` | 頁面內的 `var …DataTable = […]` |
| 前十大持股 | `parse_top10_html` | `id="tabsTen-largest"` 的表格 |

### 在自己電腦跑（GitHub 被官網擋下時）

```bash
pip install -r requirements.txt
```

```bash
python main.py --force --out output
```

```bash
python tools/collect.py output data
```

再把 `data` 資料夾上傳到 GitHub，「快速發布」會自動重建網站。

### 接手當天要做的 3 件事

1. 到專案右上角按 **Watch → All Activity**，才會收到 Issue 的通知信。
2. 編輯 `.github/workflows/update.yml`，把 `cron` 的分鐘改一下再存檔。GitHub 只會把排程失敗的信寄給**最後修改排程的人**。
3. 手動跑一次「更新基金資料」，確認網頁徽章是綠色。

專案移交到別的帳號後網址會變。右上角選單的連結要改兩處：本專案 `config.py` 的 `QUERY_URL`，以及 fund-query 專案 `sources.yaml` 的 `portfolio_url`。

## 使用統計

人數與用量和 fund-query 共用同一個統計服務，結果在[使用統計頁](https://toooooooommyccccc05.github.io/fund-query/stats.html)。不要這個功能時，把 `config.py` 的 `COUNTER_URL` 改成 `""`。

## 常改的設定

| 想改什麼 | 改哪裡 |
|---|---|
| 網址、抓取範圍、間隔、檢查門檻、歷史版本數 | `config.py`，每項都有中文說明 |
| 更新時間 | `.github/workflows/update.yml` 的 `cron`（UTC，台灣時間減 8 小時） |
| 網頁版面 | `tools/build_site.py` |
| 套件版本 | `requirements.txt` |

## 保護機制

- **資料閘門：** 與上一次同範圍的資料相比，減少超過 10%、整批變空白或日期倒退，就不採用。
- **防止慢慢變少：** 檔數也跟 90 天內的最高值比。
- **個別基金缺資料：** 網頁用較早的版本補上並標示日期；Excel 維持當次抓到的內容。
- **歷史版本：** 保留最近 26 次，隨時可下載。
- **版本全部鎖定：** 套件、Python 3.12、Ubuntu 24.04。

## 檔案

```
config.py                設定
main.py fetch.py parse.py report.py   爬蟲
tools/collect.py         資料閘門，把結果存進 data/
tools/build_site.py      產生網頁
tools/test_gate.py       用壞資料測試閘門，每次更新前自動執行
alert.py                 異常時自動開 Issue，恢復後關閉；兩個專案各有一份相同的，要改請一起改
.github/workflows/watch.yml   每天檢查另一個網站有沒有正常更新
data/                    歷史資料、runs.json（版本紀錄）、health.json（最近一次的異常）
docs/                    網站內容（自動產生，不要手動改）
```
