"""設定檔：延遲、輸出路徑、抓取範圍都在這裡改。命令列參數會覆蓋這裡的預設值。"""
from pathlib import Path

BASE_URL = "https://www.blackrock.com"

# 基金清單（產品篩選器背後的 JSON 端點），台灣站與香港站各一個
_SCREENER = ("/product-screener/product-screener-v3.1.jsn?dcrPath=/templatedata/config/product-screener-v3/"
             "data/zh/{site}-one/product-screener-backend-config&siteEntryPassthrough=true")
FUND_LIST_URLS = {
    "tw": BASE_URL + "/tw" + _SCREENER.format(site="tw"),
    "hk": BASE_URL + "/hk/zh" + _SCREENER.format(site="hk"),
}

# 基金範圍以哪個站的清單為準："tw" = 台灣有賣的基金（A2 USD 約 50 檔）；"hk" = 香港站全部（A2 USD 約 82 檔）
UNIVERSE_SITE = "tw"
# 投資分布與持股從哪個站抓："hk" 有參考指標與加減碼（Net），"tw" 沒有
DATA_SITE = "hk"

# 抓取範圍：產品類型
#   BLK_MUTUAL_FUND_DATA = 共同基金（境外基金等）
#   ISHARES_FUND_DATA    = 台灣 iShares ETF
# 例如只要境外/共同基金：INCLUDE_PRODUCT_TYPES = ["BLK_MUTUAL_FUND_DATA"]
INCLUDE_PRODUCT_TYPES = ["BLK_MUTUAL_FUND_DATA", "ISHARES_FUND_DATA"]

# 抓取範圍：級別篩選（級別名稱, 幣別）。級別名稱需完全相同，所以「A2 避險股份」不會被選到。
# 設成 [] 或 None 代表全部級別都抓。ETF 沒有級別，設了篩選就會被排除。
#   例：只要 A2 USD           → [("A2", "USD")]
#   例：A2 USD 與 A2 TWD 避險 → [("A2", "USD"), ("A2 避險股份", "TWD")]
INCLUDE_CLASSES = [("A2", "USD")]

# 測試用（python main.py --test）：股票型、債券型，加上香港站範例 229936 世界金融。
# 用 --test 或 --ids 指定時，不套用上面的級別篩選。
TEST_FUND_IDS = ["230010", "228341", "229936"]

# 請求設定
DELAY_RANGE = (1.0, 3.0)  # 每個請求之間隨機延遲（秒）
MAX_RETRIES = 3           # 遇到 429/5xx 或連線錯誤時，最多重試次數
BACKOFF_BASE = 5.0        # 指數退避：5, 10, 20 秒（再加 0~1 秒隨機）
TIMEOUT = 60              # 單一請求逾時（秒）
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# 資料閘門與網頁：與上一次同範圍的資料相比，超過比例就不採用新資料，網站保留上一版並開 Issue 通知
MAX_DROP_PERCENT = 10     # 基金檔數、配置總筆數減少，或配置／參考指標／持股變空白的基金，超過這個比例
PEAK_DAYS = 90            # 檔數也跟最近這幾天的最高值比，防止每次少一點、慢慢變少
MAX_AGE_DAYS = 10         # 超過幾天沒更新，網頁上方顯示紅色提醒（每週更新一次）
QUERY_URL = "https://toooooooommyccccc05.github.io/fund-query/"  # 右上角選單的另一個網站
COUNTER_URL = "https://fund-counter.howmanypeople.workers.dev"      # 人數與用量統計（與 fund-query 共用）；留空 "" = 關閉
KEEP_RUNS = 26            # 歷史版本保留幾次（每週一次，約半年）

# 輸出
OUTPUT_DIR = Path(__file__).resolve().parent / "output"
STATE_DIR_NAME = "state"  # 已成功的基金存在 output/state/<資料站>/<基金ID>.json，重跑時跳過
LOG_FILE_NAME = "blackrock_tw.log"
