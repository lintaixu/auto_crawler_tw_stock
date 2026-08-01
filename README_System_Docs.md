# 自動化股市爬蟲系統 (Auto Crawler) 專案文件

## 1. 專案概述 (Project Overview)
本系統旨在自動化每日爬取台灣證券交易所 (TWSE) 與證券櫃檯買賣中心 (TPEX) 的個股交易資料 (CSV)，並將資料標準化後儲存至指定的 NAS 網路儲存空間。系統支援自動排程、斷點續傳、驗證碼辨識 (CNN Model) 及瀏覽器模擬 (DrissionPage)。

## 2. 系統架構 (System Architecture)

### 2.1 核心邏輯
*   **進入點 (Entry Point)**: `main.py` 作為中央控制台，負責協調上市與上櫃的爬取任務。
*   **排程系統 (Scheduler)**: 使用 Python `schedule` 套件，預設於每日 **22:00** 啟動。
*   **隔離執行 (Isolation)**:
    *   **TWSE**: 透過 `subprocess` 呼叫獨立的虛擬環境 (`TWSE_crawler/venv312`) 執行，避免套件衝突（特別是 TensorFlow/Keras 版本敏感度）。
    *   **TPEX**: 使用 `DrissionPage` 直接控制瀏覽器行為，模擬真實使用者操作以繞過 Cloudflare 驗證。
*   **儲存策略 (Storage)**:
    *   路徑結構：`/mnt/nas/stockdata/[股票代號]/[YYYYMMDD]/`
    *   檔案命名：`[股票代號].csv` 或 `[股票代號]_formatted.csv`

### 2.2 目錄結構
```
/home/alex/auto_crawler/
├── main.py                 # 主程式 (協調器、排程、參數解析)
├── run.sh                  # 啟動腳本 (自動處理 venv 啟用)
├── database_uploader.py    # 資料庫上傳模組 (PostgreSQL)
├── requirements.txt        # 主環境依賴套件
├── logs/                   # 執行日誌與報告
├── TWSE_crawler/           # [上市] 爬蟲模組
│   ├── main.py             # TWSE 具體爬蟲邏輯 (驗證碼辨識)
│   ├── twse_cnn_model.hdf5 # CNN 驗證碼辨識模型
│   └── venv312/            # TWSE 專用獨立虛擬環境
└── TPEX_crawler/           # [上櫃] 爬蟲模組
    └── main.py             # TPEX 具體爬蟲邏輯 (DrissionPage)
```

## 3. 關鍵檔案說明 (Key Files)

| 檔名 | 說明 |
| :--- | :--- |
| **run.sh** | **建議的操作入口**。Bash 腳本，負責啟用 Python 虛擬環境並傳遞指令參數。 |
| **main.py** | 核心程式。包含 `run_daily_task` (執行邏輯) 與 `start_scheduler` (排程邏輯)。 |
| **requirements.txt** | 定義主程式執行所需的 Python 套件 (如 `schedule`, `pandas`, `DrissionPage`)。 |
| **TWSE_crawler/twse_cnn_model.hdf5** | 訓練好的卷積神經網路模型，用於破解證交所圖形驗證碼。 |

## 4. 操作指南 (Operation Guide)

### 4.1 基本指令 (Manual Execution)
所有操作建議透過 `run.sh` 執行，它會自動處理環境變數。

*   **立即執行 (全部爬取)**
    ```bash
    ./run.sh --run
    ```

*   **立即執行 (指定日期)** 
    *用途：補跑特定日期的資料（例如週五資料週日跑）*
    ```bash
    # 格式: ./run.sh --run [無限制請填None或留空] [日期YYYYMMDD]
    ./run.sh --run 20260206
    ```

*   **立即執行 (限制數量)**
    *用途：測試用，只爬取前 N 檔股票*
    ```bash
    ./run.sh --run 3
    ```

*   **啟動每日排程**
    *用途：進入等待模式，每晚 22:00 自動執行*
    ```bash
    ./run.sh --schedule
    ```

### 4.2 背景執行管理 (Tmux)
為了讓爬蟲在斷開 SSH 連線後持續執行，使用 `tmux` 是最佳實踐。

*   **啟動背景爬蟲 (標準流程)**
    建立一個名為 `crawler` 的 session，先補跑一次指定日期，結束後自動進入排程：
    cd /home/alex/auto_crawler
tmux new -s crawler -d './run.sh --schedule'

*   **進入查看 (Attach)**
    查看目前的執行進度或 log：
    ```bash
    
    `tmux attach -t crawler``

*   **離開畫面 (Detach)**
    在 tmux 畫面中，**不要按 Ctrl+C** (這會停止程式)。
    請按：`Ctrl` + `b`，放開後按 `d`。

*   **強制停止與刪除**
    ```bash
    tmux kill-session -t crawler
    ```

## 5. 常見問題與維護

*   **Q: 資料存在哪裡？**
    *   A: `/mnt/nas/stockdata/`。請確保該路徑已正確掛載 NAS。
*   **Q: 為什麼會有 `TWSE_crawler/venv312`？**
    *   A: TWSE 爬蟲依賴特定的 TensorFlow/Keras 版本，與主環境分開以確保穩定性。
*   **Q: 若遇到 `DrissionPage` 錯誤？**
    *   A: TPEX 爬蟲依賴瀏覽器。請確認系統已安裝 Chrome/Chromium 且版本與驅動程式相容。

