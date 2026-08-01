#!/usr/bin/env python3
"""
簡單測試 - 檢查櫃買中心網站和股票資料
"""

from main import scrape_tpex_broker_bs
import time

def test_single_stock():
    """測試單一活躍股票"""
    print("=" * 50)
    print("測試活躍上櫃股票 - 使用虛擬顯示器")
    print("=" * 50)
    
    # 選擇一些更活躍的上櫃股票
    active_stocks = ["3006", "6488", "8069", "2642"]  # 晶豪科、天揚、元太、宅配通
    
    for stock in active_stocks:
        print(f"\n測試股票: {stock}")
        try:
            result = scrape_tpex_broker_bs(
                stock, 
                "test_final", 
                format_output=False,  # 先不格式化，直接看原始下載
                headless=False
            )
            
            if result:
                print(f"✓ {stock} 測試成功！")
                print("檢查下載檔案...")
                
                # 檢查實際下載的檔案
                import os
                download_files = []
                for dir_path in ["test_final", "/home/alex/下載"]:
                    if os.path.exists(dir_path):
                        files = [f for f in os.listdir(dir_path) if 'broker' in f.lower() or stock in f]
                        download_files.extend([(dir_path, f) for f in files])
                
                for dir_path, file in download_files:
                    full_path = os.path.join(dir_path, file)
                    size = os.path.getsize(full_path)
                    print(f"  檔案: {full_path} (大小: {size} bytes)")
                    
                    if size > 0:
                        print(f"  ✓ 找到有效檔案！")
                        return True
                        
                break  # 成功就跳出
            else:
                print(f"✗ {stock} 失敗")
                
        except Exception as e:
            print(f"✗ {stock} 錯誤: {e}")
            
        time.sleep(3)  # 等待3秒再試下一個
        
    print("\n所有測試完成")
    return False

if __name__ == "__main__":
    success = test_single_stock()
    if success:
        print("\n🎉 測試成功！虛擬顯示器模式正常工作")
    else:
        print("\n⚠️ 可能今天這些股票沒有交易資料，或者需要嘗試其他股票")
    
    print("\n使用方式:")
    print("xvfb-run python your_script.py")