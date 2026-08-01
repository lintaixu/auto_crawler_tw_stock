#!/usr/bin/env python3
"""
TPEX 有頭模式測試腳本 - 適用於Linux桌面環境
基於您提供的Windows程式邏輯，針對Linux環境優化
"""

from main import scrape_tpex_broker_bs, batch_scrape
import time

def interactive_test():
    """互動式測試"""
    print("=" * 60)
    print("櫃買中心券商買賣證券日報表爬蟲 - Linux有頭模式")
    print("=" * 60)
    print("注意：將會開啟瀏覽器視窗，請確保您的Linux桌面環境可正常顯示")
    print()

    # 詢問測試方式
    print("請選擇測試方式:")
    print("1. 快速測試 (預設股票代碼)")
    print("2. 自訂股票代碼測試")
    print("3. 批次測試多個股票")
    
    choice = input("\n請輸入選擇 (1-3): ").strip()
    
    if choice == "1":
        # 快速測試
        print("\n=== 快速測試模式 ===")
        test_stocks = ["6488", "4956", "3006"]  # 較活躍的上櫃股票
        print(f"將測試以下股票: {test_stocks}")
        
        try:
            for stock in test_stocks:
                print(f"\n--- 測試股票: {stock} ---")
                result = scrape_tpex_broker_bs(stock, "test_downloads_gui", headless=False)
                
                if result:
                    print(f"✓ {stock} 測試成功！")
                    break  # 成功一個就停止
                else:
                    print(f"✗ {stock} 測試失敗")
                    
                time.sleep(2)  # 等待2秒再試下一個
                
        except KeyboardInterrupt:
            print("\n測試被用戶中止")
        
    elif choice == "2":
        # 自訂股票代碼
        print("\n=== 自訂股票代碼測試 ===")
        stock_code = input("請輸入上櫃股票代碼 (例如: 6488): ").strip()
        
        if stock_code:
            print(f"\n測試股票: {stock_code}")
            try:
                result = scrape_tpex_broker_bs(stock_code, "test_downloads_gui", headless=False)
                
                if result:
                    print(f"✓ {stock_code} 測試成功！")
                    print(f"檔案已儲存至 test_downloads_gui 目錄")
                else:
                    print(f"✗ {stock_code} 測試失敗")
                    
            except KeyboardInterrupt:
                print("\n測試被用戶中止")
        else:
            print("未輸入股票代碼，測試結束")
            
    elif choice == "3":
        # 批次測試
        print("\n=== 批次測試模式 ===")
        num_stocks = input("請輸入要測試的股票數量: ").strip()
        
        try:
            num_stocks = int(num_stocks)
            if num_stocks <= 0:
                print("數量必須大於0")
                return
                
            stock_codes = []
            for i in range(num_stocks):
                stock = input(f"請輸入第 {i+1} 個股票代碼: ").strip()
                if stock:
                    stock_codes.append(stock)
                    
            if stock_codes:
                print(f"\n將測試以下股票: {stock_codes}")
                print("開始批次測試...\n")
                
                try:
                    results = batch_scrape(stock_codes, "test_downloads_gui", delay=3, headless=False)
                    
                    print("\n" + "=" * 50)
                    print("批次測試結果:")
                    print("=" * 50)
                    
                    success_count = 0
                    for stock, success in results.items():
                        status = "✓ 成功" if success else "✗ 失敗"
                        print(f"{stock}: {status}")
                        if success:
                            success_count += 1
                            
                    print(f"\n總結: {success_count}/{len(stock_codes)} 成功")
                    
                except KeyboardInterrupt:
                    print("\n批次測試被用戶中止")
            else:
                print("未輸入任何股票代碼")
                
        except ValueError:
            print("請輸入有效的數字")
            
    else:
        print("無效選擇")

    print("\n測試完成！")
    print("\n使用說明:")
    print("- 有頭模式下您可以看到瀏覽器操作過程")
    print("- 如果遇到Cloudflare驗證，程式會自動等待")
    print("- 下載的檔案會保存在 test_downloads_gui 目錄")
    print("- 如要在其他程式中使用無頭模式，請設定 headless=True")

def debug_mode():
    """除錯模式 - 步驟式執行"""
    print("\n=== 除錯模式 ===")
    print("此模式會詳細顯示每個步驟，適合調試問題")
    
    stock_code = input("請輸入要調試的股票代碼: ").strip()
    if not stock_code:
        print("未輸入股票代碼")
        return
        
    print(f"\n開始除錯模式測試: {stock_code}")
    print("注意：瀏覽器視窗會保持開啟，您可以手動觀察每個步驟")
    
    try:
        # 詳細模式
        result = scrape_tpex_broker_bs(stock_code, "debug_downloads", headless=False)
        
        print("\n除錯完成！")
        if result:
            print("✓ 測試成功")
        else:
            print("✗ 測試失敗 - 請查看上方輸出找出問題")
            
    except Exception as e:
        print(f"除錯過程發生錯誤: {e}")

if __name__ == "__main__":
    print("檢查桌面環境...")
    
    # 簡單檢查是否有X11顯示
    import os
    if 'DISPLAY' not in os.environ:
        print("⚠ 警告: 未檢測到圖形界面環境 (DISPLAY變數)")
        print("   如果您在SSH連線，請確保啟用了X11轉發")
        print("   或者在有桌面的環境中運行此腳本")
        
    choice = input("\n是否繼續? (y/n): ").strip().lower()
    if choice in ['y', 'yes', '是']:
        print("\n選擇運行模式:")
        print("1. 互動式測試 (推薦)")
        print("2. 除錯模式")
        
        mode = input("請選擇 (1-2): ").strip()
        
        if mode == "1":
            interactive_test()
        elif mode == "2":
            debug_mode()
        else:
            print("無效選擇")
    else:
        print("測試已取消")