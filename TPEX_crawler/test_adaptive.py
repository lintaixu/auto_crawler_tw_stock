#!/usr/bin/env python3
"""
TPEX 爬蟲 - 適應性頭模式測試
自動檢測環境並選擇合適的模式
"""

from main import scrape_tpex_broker_bs, batch_scrape
import os
import time

def check_display_environment():
    """檢查顯示環境"""
    has_display = 'DISPLAY' in os.environ
    has_wayland = 'WAYLAND_DISPLAY' in os.environ
    
    print("環境檢測:")
    print(f"  DISPLAY: {'有' if has_display else '無'}")
    print(f"  WAYLAND_DISPLAY: {'有' if has_wayland else '無'}")
    
    if has_display:
        print(f"  DISPLAY值: {os.environ['DISPLAY']}")
    if has_wayland:
        print(f"  WAYLAND_DISPLAY值: {os.environ['WAYLAND_DISPLAY']}")
        
    return has_display or has_wayland

def setup_virtual_display():
    """嘗試設置虛擬顯示"""
    try:
        # 嘗試安裝和使用 xvfb-run
        import subprocess
        result = subprocess.run(['which', 'xvfb-run'], capture_output=True)
        if result.returncode == 0:
            print("找到 xvfb-run，可使用虛擬顯示")
            return True
        else:
            print("未找到 xvfb-run")
            return False
    except:
        return False

def run_test_with_mode(headless_mode=False):
    """運行測試"""
    mode_desc = "無頭模式" if headless_mode else "有頭模式"
    print(f"\n使用 {mode_desc} 進行測試...")
    
    # 測試股票
    test_stocks = ["6488", "4956"]
    
    try:
        for stock in test_stocks:
            print(f"\n--- 測試股票: {stock} ---")
            result = scrape_tpex_broker_bs(
                stock, 
                "test_downloads_adaptive", 
                headless=headless_mode
            )
            
            if result:
                print(f"✓ {stock} 測試成功！")
                return True  # 成功一個就足夠
            else:
                print(f"✗ {stock} 測試失敗")
                
            time.sleep(2)
            
    except Exception as e:
        print(f"測試過程發生錯誤: {e}")
        
    return False

def main():
    """主函數"""
    print("=" * 60)
    print("TPEX 爬蟲 - 智能模式選擇")
    print("=" * 60)
    
    # 檢查顯示環境
    has_gui = check_display_environment()
    
    if has_gui:
        print("\n✓ 檢測到圖形環境，建議使用有頭模式")
        
        choice = input("\\n選擇運行模式:\\n1. 有頭模式 (推薦)\\n2. 無頭模式\\n請選擇 (1-2): ").strip()
        
        if choice == "1":
            success = run_test_with_mode(headless_mode=False)
        else:
            success = run_test_with_mode(headless_mode=True)
            
    else:
        print("\\n! 未檢測到圖形環境")
        print("\\n解決方案:")
        print("1. 如果您有桌面環境，請嘗試:")
        print("   export DISPLAY=:0")
        print("   然後重新運行此腳本")
        print("\\n2. 安裝虛擬顯示器 (推薦):")
        print("   sudo apt update && sudo apt install xvfb")
        print("   然後使用: xvfb-run python test_adaptive.py")
        print("\\n3. 使用無頭模式 (可能遇到Cloudflare問題):")
        
        choice = input("\\n是否嘗試無頭模式? (y/n): ").strip().lower()
        
        if choice in ['y', 'yes', '是']:
            print("\\n警告: 無頭模式可能無法通過Cloudflare驗證")
            success = run_test_with_mode(headless_mode=True)
        else:
            print("\\n建議設置圖形環境後再次嘗試")
            return
    
    print(f"\\n{'='*60}")
    if has_gui:
        print("測試完成！")
    else:
        print("如需最佳效果，請在有桌面環境的情況下運行")
    print("="*60)

if __name__ == "__main__":
    main()