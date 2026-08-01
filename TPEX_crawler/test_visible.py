#!/usr/bin/env python3
"""
TPEX 爬蟲測試 - 可視模式
用於測試和調試
"""

from main import scrape_tpex_broker_bs
import os

def test_with_visible_browser():
    """使用可視瀏覽器進行測試"""
    # 修改主程式以使用可視模式
    from main import _get_optimized_browser_options
    
    # 臨時修改瀏覽器設定
    def get_visible_browser_options(download_dir):
        from DrissionPage import ChromiumOptions
        co = ChromiumOptions()
        
        # 移除無頭模式以便觀察
        # co.headless()  # 註解掉此行
        
        co.set_argument('--no-sandbox')
        co.set_argument('--disable-dev-shm-usage')
        
        # 設定下載目錄
        abs_download_dir = os.path.abspath(download_dir)
        co.set_paths(download_path=abs_download_dir)
        
        co.set_pref('download.default_directory', abs_download_dir)
        co.set_pref('download.prompt_for_download', False)
        
        print(f"可視模式下載目錄: {abs_download_dir}")
        return co
    
    # 暫時替換函數
    import main
    original_function = main._get_optimized_browser_options
    main._get_optimized_browser_options = get_visible_browser_options
    
    try:
        # 測試不同的股票代碼
        test_stocks = ["6488", "4956", "3006"]  # 不同的上櫃股票
        
        for stock in test_stocks:
            print(f"\n=== 測試股票: {stock} ===")
            result = scrape_tpex_broker_bs(stock, "test_downloads_visible")
            if result:
                print(f"✓ {stock} 成功")
                break
            else:
                print(f"✗ {stock} 失敗")
    
    finally:
        # 恢復原函數
        main._get_optimized_browser_options = original_function

if __name__ == "__main__":
    test_with_visible_browser()