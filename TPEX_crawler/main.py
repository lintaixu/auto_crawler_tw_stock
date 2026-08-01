from DrissionPage import ChromiumPage, ChromiumOptions
import time
import os
import shutil
import tempfile
import pandas as pd
import glob
from datetime import datetime

# 預設下載目錄 - 使用相對於本檔案的路徑
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DOWNLOAD_DIR = os.path.join(SCRIPT_DIR, "downloads")

def take_screenshot(page, name, stock_code, screenshot_dir=None):
    """
    截圖輔助函數
    """
    if not screenshot_dir:
        return
        
    try:
        filename = f"{stock_code}_{name}_{datetime.now().strftime('%H%M%S')}.png"
        filepath = os.path.join(screenshot_dir, filename)
        page.get_screenshot(path=filepath)
        print(f"  截圖已保存: {filepath}")
    except Exception as e:
        print(f"截圖失敗: {e}")
        pass

def _check_downloaded_files(stock_code, download_dir):
    """檢查已下載的檔案"""
    patterns = [
        f"{stock_code}*.csv",
        f"*{stock_code}*.csv",
        "brokerBS*.csv",
        "brokerBS*"  # 沒有副檔名的情況
    ]

    # 同時檢查指定目錄和系統下載目錄
    search_dirs = [download_dir]
    system_download_dir = os.path.expanduser("~/下載")
    if os.path.exists(system_download_dir):
        search_dirs.append(system_download_dir)
    
    for search_dir in search_dirs:
        for pattern in patterns:
            files = glob.glob(os.path.join(search_dir, pattern))
            if files:
                # 檢查檔案大小，排除空檔案
                valid_files = [f for f in files if os.path.getsize(f) > 0]
                if valid_files:
                    found_file = max(valid_files, key=os.path.getctime)
                    print(f"找到下載檔案: {found_file} (大小: {os.path.getsize(found_file)} bytes)")
                    return found_file
                else:
                    print(f"找到檔案但大小為 0: {files}")

    return None

def _format_csv_for_database(csv_file, stock_code, output_dir=None):
    """
    將下載的CSV檔案轉換成資料庫需要的格式

    Args:
        csv_file: 原始CSV檔案路徑
        stock_code: 股票代號
        output_dir: 輸出目錄，預設為原檔案目錄

    Returns:
        str: 格式化後的CSV檔案路徑
    """
    try:
        print(f"開始格式化 {csv_file}...")

        # TPEX格式有標題行，需要跳過前兩行
        # 第1行：券商買賣證券成交價量資訊
        # 第2行：證券代碼,xxxx
        # 第3行：序號,券商,價格,買進股數,賣出股數（欄位名稱）
        df = pd.read_csv(csv_file, skiprows=2, encoding='utf-8-sig')

        # 檢查是否為空或格式不正確
        if df.empty or len(df.columns) < 5:
            print(f"CSV檔案格式不正確或為空")
            return None

        # 移除引號並轉換資料類型
        for col in df.columns:
            if df[col].dtype == 'object':
                df[col] = df[col].astype(str).str.strip().str.replace('"', '')

        # 重新命名欄位以符合資料庫格式
        # 原始格式：序號,券商,價格,買進股數,賣出股數
        if '券商' in df.columns:
            # 提取券商代碼和名稱
            if df['券商'].str.contains(' ').any():
                df[['broker_id', 'broker_name']] = df['券商'].str.split(' ', n=1, expand=True)
            else:
                df['broker_id'] = df['券商']
                df['broker_name'] = df['券商']

        # 確保數值欄位為數值類型
        if '價格' in df.columns:
            df['價格'] = pd.to_numeric(df['價格'], errors='coerce')
        if '買進股數' in df.columns:
            df['買進股數'] = pd.to_numeric(df['買進股數'], errors='coerce')
        if '賣出股數' in df.columns:
            df['賣出股數'] = pd.to_numeric(df['賣出股數'], errors='coerce')

        # 填充 NaN 值為 0
        df = df.fillna(0)

        # 計算買賣差額
        if '買進股數' in df.columns and '賣出股數' in df.columns:
            df['buy_sell_diff'] = df['買進股數'] - df['賣出股數']

        # 按券商分組，彙總交易資料
        if 'broker_id' in df.columns and '價格' in df.columns:
            grouped = df.groupby(['broker_id', 'broker_name']).agg({
                '買進股數': 'sum',
                '賣出股數': 'sum',
                '價格': ['mean', 'min', 'max']
            }).reset_index()

            # 展平多層欄位名稱
            grouped.columns = ['broker_id', 'broker_name', 'total_buy', 'total_sell',
                             'avg_price', 'min_price', 'max_price']

            # 重新計算買賣差額
            grouped['buy_sell_diff'] = grouped['total_buy'] - grouped['total_sell']

            # 計算交易金額（估算）
            grouped['buy_amount'] = grouped['total_buy'] * grouped['avg_price']
            grouped['sell_amount'] = grouped['total_sell'] * grouped['avg_price']

            # 添加股票代碼和日期
            grouped['stock_id'] = stock_code
            grouped['trade_date'] = datetime.now().strftime('%Y-%m-%d')

            # 重新排列欄位順序
            columns_order = ['trade_date', 'stock_id', 'broker_id', 'broker_name',
                           'total_buy', 'total_sell', 'buy_sell_diff',
                           'avg_price', 'min_price', 'max_price',
                           'buy_amount', 'sell_amount']

            grouped = grouped[columns_order]

            # 儲存格式化後的檔案
            output_path = output_dir or os.path.dirname(csv_file)
            formatted_file = os.path.join(output_path, f"{stock_code}_formatted.csv")
            grouped.to_csv(formatted_file, index=False, encoding='utf-8-sig')

            print(f"✓ 格式化完成，共 {len(grouped)} 筆券商資料")
            print(f"✓ 已儲存至: {formatted_file}")

            return formatted_file

        return None

    except Exception as e:
        print(f"格式化CSV檔案時發生錯誤: {e}")
        import traceback
        traceback.print_exc()
        return None

def scrape_tpex_broker_bs(stock_code, download_dir=None, format_output=True, headless=False, enable_screenshot=True):
    """
    爬取上櫃股票券商買賣資料
    
    Args:
        stock_code: 股票代號
        download_dir: 下載目錄
        format_output: 是否格式化輸出
        headless: 是否無頭 (本實作強制使用固定端口與 Xvfb)
        enable_screenshot: 是否啟用截圖
    """
    # 1. 設定下載目錄
    save_dir = download_dir or DEFAULT_DOWNLOAD_DIR
    # 確保絕對路徑
    save_dir = os.path.abspath(save_dir)
    os.makedirs(save_dir, exist_ok=True)
    
    # 2. 設定截圖目錄
    screenshot_dir = None
    if enable_screenshot:
        screenshot_dir = os.path.join(save_dir, "screenshots")
        os.makedirs(screenshot_dir, exist_ok=True)

    print(f"正在爬取股票 {stock_code} (Clean Version)...")
    
    # 3. 確保設定 DISPLAY (Linux)
    if 'DISPLAY' not in os.environ and os.name != 'nt':
        os.environ['DISPLAY'] = ':99'

    # 4. 初始化 ChromiumOptions
    co = ChromiumOptions()
    co.set_local_port(9333)
    co.set_paths(browser_path='/usr/bin/chromium-browser')
    
    # 基本參數
    co.set_argument('--no-sandbox')
    co.set_argument('--disable-gpu')
    co.set_argument('--disable-dev-shm-usage') 
    co.set_argument('--disable-infobars')
    co.set_argument('--window-size=1920,1080')
    
    # Cloudflare 繞過
    co.set_argument('--excludeSwitches', 'enable-automation')
    co.set_argument('--useAutomationExtension', False)
    
    # 使用臨時使用者資料夾 (隔離 session)
    temp_user_data = tempfile.mkdtemp()
    co.set_user_data_path(temp_user_data)
    
    # 下載設定
    co.set_pref('download.default_directory', save_dir)
    co.set_pref('download.prompt_for_download', False)
    co.set_pref('safebrowsing.enabled', True)

    page = None
    try:
        page = ChromiumPage(addr_or_opts=co)
        # 雙重保險
        page.set.download_path(save_dir)
        
        print(f"前往查詢頁面: {stock_code}...")
        page.get('https://www.tpex.org.tw/zh-tw/mainboard/trading/info/brokerBS.html', retry=3, timeout=30)
        
        if enable_screenshot:
            take_screenshot(page, "01_loaded", stock_code, screenshot_dir)
        
        time.sleep(2)
        
        # 5. 等待頁面就緒 (Cloudflare 檢測)
        print("等待頁面就緒...")
        max_wait = 20
        verified = False
        for i in range(max_wait):
            # 檢查代號輸入框
            if page.ele('@name=code', timeout=1):
                print("✓ 頁面已就緒")
                verified = True
                break
            
            # 檢查 Cloudflare
            if page.ele('xpath://iframe[starts-with(@id, "cf-turnstile")]'):
                 print("檢測到 Cloudflare 驗證中...")
            
            time.sleep(1)
            
        if enable_screenshot:
            take_screenshot(page, "02_verified_status", stock_code, screenshot_dir)
        
        if not verified:
            print("⚠ 等待超時，嘗試繼續...")

        # 6. 輸入代號
        stk_input = page.ele('@name=code')
        if stk_input:
            stk_input.click()
            time.sleep(0.5)
            stk_input.clear()
            stk_input.input(stock_code)
            print(f"✓ 輸入代號: {stock_code}")
            time.sleep(1)
            
            if enable_screenshot:
                take_screenshot(page, "03_input_filled", stock_code, screenshot_dir)
        else:
            print("✗ 找不到股票代號輸入框")
            return None

        # 7. 點擊下載
        print("準備下載 CSV...")
        
        # 尋找下載按鈕 (多種可能)
        download_btn = page.ele('text:下載 CSV (UTF-8)', timeout=3) or page.ele('text:下載 CSV', timeout=2)
        
        if download_btn:
            print("✓ 找到下載按鈕，點擊中...")
            download_btn.click()
            
            if enable_screenshot:
                take_screenshot(page, "04_download_clicked", stock_code, screenshot_dir)
            
            # 等待下載 - 固定等待 15 秒確保寫入完成
            print("等待下載完成 (15秒)...")
            time.sleep(15)
            
            # 檢查檔案
            downloaded_file = _check_downloaded_files(stock_code, save_dir)
            
            if downloaded_file:
                print(f"✓ 成功下載: {downloaded_file}")
                
                if format_output:
                    return _format_csv_for_database(downloaded_file, stock_code, save_dir)
                else:
                    return "Downloaded"
            else:
                print("⚠ 下載檔案未出現 (檢查是否為 0 byte 或未下載)")
        else:
            print("✗ 找不到下載按鈕")
            if enable_screenshot:
                take_screenshot(page, "04_no_download_btn", stock_code, screenshot_dir)
            return None

    except Exception as e:
        print(f"執行過程發生錯誤: {e}")
        import traceback
        traceback.print_exc()
        return None
    finally:
        if page:
            try:
                page.quit()
            except:
                pass
        # 清理臨時目錄
        try:
            shutil.rmtree(temp_user_data, ignore_errors=True)
        except:
            pass

if __name__ == "__main__":
    # 簡單自我測試
    res = scrape_tpex_broker_bs("6488", enable_screenshot=True)
    print(f"結果: {res}")
