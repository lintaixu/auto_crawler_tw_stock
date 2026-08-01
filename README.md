# 台灣股市爬蟲控制台 Taiwan Stock Crawler

自動爬取台灣證交所（TWSE 上市）與櫃買中心（TPEX 上櫃）**全市場個股的券商買賣日資料**，
內建網頁控制台：排程設定、即時進度、以實際儲存檔案為準的每日資料完整度檢查。

![Dashboard](docs/screenshot_dashboard.png)

## 功能特色

- **網頁控制台（Web UI）**
  - 排程設定：每日執行時間、只在平日（週一至週五）執行、市場選擇、數量限制
  - 即時進度：兩市場進度條、成功／失敗統計、目前正在爬取的股票代碼、即時日誌
  - 手動控制：可單獨執行上市或上櫃，執行中可安全停止
  - 爬蟲心情狀態列：平日待機精神飽滿、爬取中幹勁十足、假日休市睡覺 zZZ
- **以實際儲存為準的資料完整度檢查**
  - 不是看爬蟲執行結果，而是逐檔掃描磁碟上實際存在的 CSV
  - 每日「應有／已儲存／缺少」統計與缺少股票清單，30 天缺檔趨勢圖
  - 補抓後自動更新，也可一鍵手動重掃
- **爬蟲能力**
  - TWSE：CNN 模型自動辨識圖形驗證碼（TensorFlow/Keras）
  - TPEX：DrissionPage 控制真實瀏覽器，繞過 Cloudflare 驗證
  - 每日自動排程、失敗記錄、執行報告
- **資料輸出**：CSV 檔案（依 `股票代碼/日期/` 目錄結構儲存），可選擇同步上傳 PostgreSQL

## 系統需求

- Python 3.12+
- Chrome / Chromium（TPEX 爬蟲需要）
- Linux / Windows / macOS

## 安裝

```bash
git clone https://github.com/lintaixu/auto_crawler_tw_stock.git
cd auto_crawler_tw_stock

# 建立主虛擬環境
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

# TWSE 爬蟲使用獨立虛擬環境（TensorFlow 版本相容性考量）
cd TWSE_crawler
python3 -m venv venv312
venv312/bin/pip install -r requirements.txt
cd ..
```

### 資料儲存位置

預設輸出到 `/mnt/nas/stockdata`（見 `main.py` 的 `OUTPUT_DIR`），請依環境修改。

### 資料庫（選用）

不設定就只存 CSV。要上傳 PostgreSQL 的話：

```bash
cp db_config.example.json db_config.json
# 編輯 db_config.json 填入連線資訊
```

## 使用方式

### 網頁控制台（建議）

```bash
./run.sh --ui          # 預設 http://localhost:5000
./run.sh --ui 8080     # 指定埠號
```

建議搭配 tmux 在背景常駐（排程功能隨控制台一起運作）：

```bash
tmux new -s crawler_ui -d './run.sh --ui'
```

### 指令列

```bash
./run.sh --run              # 立即爬取全部（上市＋上櫃）
./run.sh --run 10           # 每市場只爬前 10 檔（測試用）
./run.sh --run 20260729     # 補抓指定日期
./run.sh --twse             # 只爬上市
./run.sh --tpex             # 只爬上櫃
./run.sh --schedule 21:30   # 純指令列排程模式（不開網頁）
```

## 專案結構

```
├── main.py                  # 爬蟲協調器（排程、監控、報告）
├── web_ui.py                # 網頁控制台（Flask）
├── templates/index.html     # 儀表板頁面
├── static/                  # Chart.js 與圖示（本地化，離線可用）
├── database_uploader.py     # PostgreSQL 上傳模組（選用）
├── TWSE_crawler/            # 上市爬蟲（CNN 驗證碼辨識）
└── TPEX_crawler/            # 上櫃爬蟲（DrissionPage 瀏覽器自動化）
```

## 注意事項

- 請合理使用，爬取間隔已內建延遲，避免對交易所網站造成負擔
- 資料僅供個人研究使用，交易所資料的使用規範請參考各網站聲明

## License

[MIT](LICENSE)
