# 自動化爬蟲專案進度報告 (2026/02/03)

## 1. 系統架構更新
- **儲存路徑變更**: 
  - 舊制: `output/YYYYMMDD/市場/股票代號/`
  - **新制**: `/mnt/nas/stockdata/[股票代號]/[YYYYMMDD]/`
  - **目的**: 配合 NAS 儲存規劃，並優化以「股票」為核心的資料檢索結構。

## 2. 程式邏輯修正
- **路徑動態生成**: 修改 `TWSECrawlerWrapper` 與 `TPEXCrawlerWrapper`，現在下載時會自動建立上述的新路徑結構。
- **初始化清理**: 移除了 `main.py` 中舊的固定 `output_dir` 變數，避免路徑衝突。
- **排程調整**: 將每日預設自動爬取時間從 `21:30`/`21:00` 統一更新為 **22:00**。

## 3. 運行環境設定
- **背景執行工具**: 安裝並配置 `tmux`。
- **目前的執行狀態**:
  - Session 名稱: `crawler`
  - 狀態: **執行中 (Listing for schedule 22:00)**
  - 啟動指令: `tmux new -s crawler -d './run.sh --schedule'`

## 4. 常用維護指令列表

### 監控與管理
* **進入監控畫面**:
  ```bash
  tmux attach -t crawler
  ```
  *(離開畫面但不停止：按 `Ctrl+b` 放開後按 `d`)*

* **檢查背景程序**:
  ```bash
  ps aux | grep main.py
  ```

### 手動操作測試
* **立即測試 (爬取前 3 檔)**:
  ```bash
  ./run.sh --run 3
  ```
* **立即執行全部**:
  ```bash
  ./run.sh --run
  ```

### 資料檢查
* **查看最新資料**:
  ```bash
  ls -R /mnt/nas/stockdata | tail -n 20
  ```

## 5. 後續建議
- 觀察今晚 22:00 的自動執行狀況，確認 `/mnt/nas/stockdata` 下是否有正確產生資料。
- 建議定期檢查 `logs/` 資料夾內的執行報告。
