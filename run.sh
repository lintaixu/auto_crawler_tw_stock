#!/bin/bash
# 台灣股市爬蟲啟動腳本
# 自動啟用虛擬環境並執行程式

# 切換到程式目錄
cd "$(dirname "$0")"

# 啟用虛擬環境
source venv/bin/activate

# 執行主程式，傳遞所有參數
# --ui [port] 會啟動 Web 控制台（預設 http://0.0.0.0:5000）
if [ "$1" = "--ui" ]; then
    shift
    python web_ui.py "$@"
else
    python main.py "$@"
fi

# 退出虛擬環境
deactivate
