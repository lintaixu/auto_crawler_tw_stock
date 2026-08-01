"""
台灣股市爬蟲整合主程式
功能：
1. 整合上市(TWSE)和上櫃(TPEX)股票資料爬取
2. 每日自動運行排程
3. 監控爬蟲狀況並記錄日誌
4. 自動獲取股票代碼列表並儲存 CSV
"""

import os
import sys
import json
import time
import logging
import schedule
import threading
import subprocess
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
import pandas as pd
import requests
import urllib3
from database_uploader import DatabaseUploader

# 關閉 SSL 警告
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# 資料庫設定：從 db_config.json 讀取（範本見 db_config.example.json）
# 檔案不存在或格式錯誤時停用資料庫上傳，只儲存 CSV
_DB_CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "db_config.json")
try:
    with open(_DB_CONFIG_FILE, "r", encoding="utf-8") as _f:
        DB_CONFIG = json.load(_f)
    DB_ENABLED = True
except (FileNotFoundError, json.JSONDecodeError):
    DB_CONFIG = {}
    DB_ENABLED = False

# 設定路徑
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TWSE_DIR = os.path.join(BASE_DIR, "TWSE_crawler")
TPEX_DIR = os.path.join(BASE_DIR, "TPEX_crawler")
LOG_DIR = os.path.join(BASE_DIR, "logs")
OUTPUT_DIR = "/mnt/nas/stockdata"

# TWSE 虛擬環境 Python 路徑 - 自動偵測作業系統
if os.name == 'nt':  # Windows
    TWSE_PYTHON = os.path.join(TWSE_DIR, "venv312", "Scripts", "python.exe")
else:  # Linux/Mac
    # 優先使用 TWSE 的虛擬環境，若不存在則使用主虛擬環境或系統 Python
    twse_venv_python = os.path.join(TWSE_DIR, "venv312", "bin", "python")
    main_venv_python = os.path.join(BASE_DIR, "venv", "bin", "python")
    
    if os.path.exists(twse_venv_python):
        TWSE_PYTHON = twse_venv_python
    elif os.path.exists(main_venv_python):
        TWSE_PYTHON = main_venv_python
    else:
        TWSE_PYTHON = sys.executable  # 使用當前 Python

# 確保目錄存在
os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)
# os.makedirs(os.path.join(OUTPUT_DIR, "twse"), exist_ok=True)
# os.makedirs(os.path.join(OUTPUT_DIR, "tpex"), exist_ok=True)

# 將爬蟲目錄加入 Python 路徑
sys.path.insert(0, TWSE_DIR)
sys.path.insert(0, TPEX_DIR)


class CrawlerLogger:
    """日誌管理器"""
    
    def __init__(self, name="stock_crawler"):
        self.logger = logging.getLogger(name)
        self.logger.setLevel(logging.DEBUG)
        
        # 清除現有的 handlers
        self.logger.handlers.clear()
        
        # 建立日誌檔案名稱（每日一個檔案）
        log_filename = os.path.join(
            LOG_DIR, 
            f"crawler_{datetime.now().strftime('%Y%m%d')}.log"
        )
        
        # 檔案處理器
        file_handler = logging.FileHandler(log_filename, encoding='utf-8')
        file_handler.setLevel(logging.DEBUG)
        
        # 控制台處理器
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.INFO)
        
        # 格式化器
        formatter = logging.Formatter(
            '%(asctime)s | %(levelname)-8s | %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        file_handler.setFormatter(formatter)
        console_handler.setFormatter(formatter)
        
        self.logger.addHandler(file_handler)
        self.logger.addHandler(console_handler)
    
    def info(self, msg):
        self.logger.info(msg)
    
    def error(self, msg):
        self.logger.error(msg)
    
    def warning(self, msg):
        self.logger.warning(msg)
    
    def debug(self, msg):
        self.logger.debug(msg)


class CrawlerMonitor:
    """爬蟲監控器"""
    
    def __init__(self, logger):
        self.logger = logger
        self.stats = {
            'twse': {'success': 0, 'failed': 0, 'total': 0, 'start_time': None, 'end_time': None, 'current': None},
            'tpex': {'success': 0, 'failed': 0, 'total': 0, 'start_time': None, 'end_time': None, 'current': None}
        }
        self.failed_stocks = {'twse': [], 'tpex': []}
        self.lock = threading.Lock()
        self.stop_requested = False

    def start_crawl(self, market):
        """開始爬取"""
        with self.lock:
            self.stats[market]['start_time'] = datetime.now()
            self.stats[market]['end_time'] = None
            self.stats[market]['success'] = 0
            self.stats[market]['failed'] = 0
            self.stats[market]['current'] = None
            self.failed_stocks[market] = []

    def set_current(self, market, stock_code):
        """記錄目前正在爬取的股票"""
        with self.lock:
            self.stats[market]['current'] = stock_code
    
    def record_success(self, market, stock_code):
        """記錄成功"""
        with self.lock:
            self.stats[market]['success'] += 1
            self.logger.debug(f"[{market.upper()}] ✓ 股票 {stock_code} 爬取成功")
    
    def record_failure(self, market, stock_code, error=None):
        """記錄失敗"""
        with self.lock:
            self.stats[market]['failed'] += 1
            self.failed_stocks[market].append(stock_code)
            error_msg = f": {error}" if error else ""
            self.logger.warning(f"[{market.upper()}] ✗ 股票 {stock_code} 爬取失敗{error_msg}")
    
    def end_crawl(self, market):
        """結束爬取"""
        with self.lock:
            self.stats[market]['end_time'] = datetime.now()
            self.stats[market]['current'] = None
    
    def get_summary(self, market=None):
        """取得摘要報告"""
        markets = [market] if market else ['twse', 'tpex']
        summary = []
        
        for m in markets:
            if self.stats[m]['start_time']:
                duration = (self.stats[m]['end_time'] or datetime.now()) - self.stats[m]['start_time']
                summary.append({
                    'market': m.upper(),
                    'success': self.stats[m]['success'],
                    'failed': self.stats[m]['failed'],
                    'total': self.stats[m]['total'],
                    'duration': str(duration).split('.')[0],
                    'failed_stocks': self.failed_stocks[m]
                })
        
        return summary
    
    def print_summary(self):
        """印出摘要報告"""
        self.logger.info("=" * 60)
        self.logger.info("爬蟲執行摘要報告")
        self.logger.info("=" * 60)
        
        for s in self.get_summary():
            self.logger.info(f"市場: {s['market']}")
            self.logger.info(f"  成功: {s['success']} 檔")
            self.logger.info(f"  失敗: {s['failed']} 檔")
            self.logger.info(f"  總計: {s['total']} 檔")
            self.logger.info(f"  耗時: {s['duration']}")
            if s['failed_stocks']:
                self.logger.info(f"  失敗股票: {', '.join(s['failed_stocks'][:10])}...")
            self.logger.info("-" * 40)
        
        self.logger.info("=" * 60)


class StockListManager:
    """股票清單管理器"""
    
    def __init__(self, logger):
        self.logger = logger
    
    def get_twse_stock_list(self):
        """取得上市股票代碼清單"""
        self.logger.info("正在取得上市(TWSE)股票清單...")
        try:
            url = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
            response = requests.get(url, timeout=30, verify=False)
            response.raise_for_status()
            data = response.json()
            df = pd.DataFrame(data)
            
            # 取股票代碼和名稱
            stock_list = df[['Code', 'Name']].rename(
                columns={'Code': '股票代碼', 'Name': '股票名稱'}
            )
            stock_list['市場'] = '上市'
            
            # 只保留 4 碼數字股票
            stock_list = stock_list[stock_list['股票代碼'].str.match(r'^\d{4}$')]
            stock_list = stock_list.drop_duplicates(subset=['股票代碼']).reset_index(drop=True)
            
            self.logger.info(f"成功取得 {len(stock_list)} 檔上市股票")
            return stock_list
            
        except Exception as e:
            self.logger.error(f"取得上市股票清單失敗: {e}")
            return pd.DataFrame()
    
    def get_tpex_stock_list(self):
        """取得上櫃股票代碼清單"""
        self.logger.info("正在取得上櫃(TPEX)股票清單...")
        try:
            url = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes"
            response = requests.get(url, timeout=30, verify=False)
            response.raise_for_status()
            data = response.json()
            df = pd.DataFrame(data)
            
            # 取股票代碼和名稱
            stock_list = df[['SecuritiesCompanyCode', 'CompanyName']].rename(
                columns={'SecuritiesCompanyCode': '股票代碼', 'CompanyName': '股票名稱'}
            )
            stock_list['市場'] = '上櫃'
            
            # 只保留 4 碼數字股票
            stock_list = stock_list[stock_list['股票代碼'].str.match(r'^\d{4}$')]
            stock_list = stock_list.drop_duplicates(subset=['股票代碼']).reset_index(drop=True)
            
            self.logger.info(f"成功取得 {len(stock_list)} 檔上櫃股票")
            return stock_list
            
        except Exception as e:
            self.logger.error(f"取得上櫃股票清單失敗: {e}")
            return pd.DataFrame()
    
    def save_stock_list(self, df, market, output_dir=OUTPUT_DIR):
        """儲存股票清單為 CSV"""
        if df.empty:
            return None
        
        filename = os.path.join(
            output_dir, 
            f"stock_list_{market}_{datetime.now().strftime('%Y%m%d')}.csv"
        )
        df.to_csv(filename, index=False, encoding='utf-8-sig')
        self.logger.info(f"股票清單已儲存至: {filename}")
        return filename


class TWSECrawlerWrapper:
    """TWSE 爬蟲包裝器 - 使用子進程呼叫虛擬環境中的 Python"""
    
    def __init__(self, logger, monitor, db_uploader=None):
        self.logger = logger
        self.monitor = monitor
        self.db_uploader = db_uploader
        # 移除固定 output_dir，改為動態生成
        
        # 檢查虛擬環境是否存在
        if not os.path.exists(TWSE_PYTHON):
            self.logger.warning(f"TWSE 虛擬環境 Python 不存在: {TWSE_PYTHON}")
    
    def download_stock(self, stock_code, date_str=None):
        """使用子進程下載單一股票資料"""
        try:
            # 建立多層次目錄結構: /mnt/nas/stockdata/stock_code/YYYYMMDD/
            if date_str is None:
                date_str = datetime.now().strftime('%Y%m%d')
                
            stock_dir = os.path.join(OUTPUT_DIR, stock_code, date_str)
            os.makedirs(stock_dir, exist_ok=True)
            
            # 建立下載腳本
            script = f'''
import sys
import os
os.chdir(r"{TWSE_DIR}")
sys.path.insert(0, r"{TWSE_DIR}")
from main import TWSECrawler
crawler = TWSECrawler(download_dir=r"{stock_dir}")
result = crawler.download_stock_csv("{stock_code}", max_retries=3)
print("SUCCESS" if result else "FAILED")
'''
            
            # 執行子進程
            result = subprocess.run(
                [TWSE_PYTHON, "-c", script],
                capture_output=True,
                text=True,
                timeout=120,  # 2 分鐘超時
                cwd=TWSE_DIR
            )
            
            # 檢查輸出
            output = result.stdout + result.stderr
            self.logger.debug(f"TWSE 子進程輸出: {output[-500:]}")
            
            if "SUCCESS" in result.stdout:
                # 上傳到資料庫
                if self.db_uploader:
                    # 由於 TWSE 爬蟲下載檔案命名可能不固定，我們掃描該目錄下的所有 CSV
                    csv_files = [f for f in os.listdir(stock_dir) if f.endswith('.csv')]
                    for f in csv_files:
                        csv_file = os.path.join(stock_dir, f)
                        # self.db_uploader.upload_twse_data(stock_code, csv_file)
                        # 暫時保留上傳邏輯，視需求啟用
                        pass
                return True
            else:
                self.logger.warning(f"TWSE 股票 {stock_code} 下載失敗")
                return False
                
        except subprocess.TimeoutExpired:
            self.logger.error(f"TWSE 股票 {stock_code} 下載超時")
            return False
        except Exception as e:
            self.logger.error(f"TWSE 股票 {stock_code} 下載失敗: {e}")
            return False
    
    def batch_download(self, stock_codes, delay=2, date_str=None):
        """批次下載股票資料"""
        self.monitor.start_crawl('twse')
        self.monitor.stats['twse']['total'] = len(stock_codes)
        
        # 若未提供日期，使用當前日期
        if date_str is None:
            date_str = datetime.now().strftime('%Y%m%d')
        
        for idx, code in enumerate(stock_codes, 1):
            if self.monitor.stop_requested:
                self.logger.warning(f"[TWSE] 收到停止指令，中斷批次下載（已處理 {idx - 1}/{len(stock_codes)}）")
                break
            self.monitor.set_current('twse', code)
            self.logger.info(f"[TWSE] [{idx}/{len(stock_codes)}] 正在處理股票: {code}")

            if self.download_stock(code, date_str=date_str):
                self.monitor.record_success('twse', code)
            else:
                self.monitor.record_failure('twse', code)
            
            if idx < len(stock_codes):
                time.sleep(delay)
        
        self.monitor.end_crawl('twse')


class TPEXCrawlerWrapper:
    """TPEX 爬蟲包裝器"""
    
    def __init__(self, logger, monitor, db_uploader=None):
        self.logger = logger
        self.monitor = monitor
        self.db_uploader = db_uploader
        self._tpex_module = None
        # 移除固定 output_dir

    def _load_tpex_module(self):
        """以明確檔案路徑載入 TPEX_crawler/main.py。
        不可用 `from main import ...`：主程式本身也叫 main，
        若 main.py 已被其他程式（如 web_ui.py）import 過，會拿到錯誤的模組。
        """
        if self._tpex_module is None:
            import importlib.util
            spec = importlib.util.spec_from_file_location(
                "tpex_crawler_main", os.path.join(TPEX_DIR, "main.py")
            )
            module = importlib.util.module_from_spec(spec)
            sys.modules["tpex_crawler_main"] = module
            spec.loader.exec_module(module)
            self._tpex_module = module
        return self._tpex_module

    def download_stock(self, stock_code, date_str=None):
        """下載單一股票資料"""
        try:
            # 建立多層次目錄結構: /mnt/nas/stockdata/stock_code/YYYYMMDD/
            if date_str is None:
                date_str = datetime.now().strftime('%Y%m%d')

            stock_dir = os.path.join(OUTPUT_DIR, stock_code, date_str)
            os.makedirs(stock_dir, exist_ok=True)

            # 切換工作目錄
            original_dir = os.getcwd()
            os.chdir(TPEX_DIR)

            scrape_tpex_broker_bs = self._load_tpex_module().scrape_tpex_broker_bs
            result = scrape_tpex_broker_bs(stock_code, download_dir=stock_dir)

            os.chdir(original_dir)
            
            if result == "Downloaded":
                 return True
            elif isinstance(result, str) and os.path.exists(result):
                # 返回的是格式化後的檔案路徑
                if self.db_uploader:
                    self.db_uploader.upload_tpex_data(stock_code, result)
                return True
            elif result is not None and isinstance(result, pd.DataFrame):
                # 儲存 DataFrame 為 CSV
                filename = os.path.join(
                    stock_dir,
                    f"{stock_code}_{date_str}.csv"
                )
                result.to_csv(filename, index=False, encoding='utf-8-sig')
                self.logger.debug(f"TPEX 股票 {stock_code} 已儲存至: {filename}")
                return True
            else:
                return False
                
        except Exception as e:
            self.logger.error(f"TPEX 股票 {stock_code} 下載失敗: {e}")
            try:
                os.chdir(original_dir)
            except:
                pass
            return False
    
    def batch_download(self, stock_codes, delay=3, date_str=None):
        """批次下載股票資料"""
        self.monitor.start_crawl('tpex')
        self.monitor.stats['tpex']['total'] = len(stock_codes)
        
        # 若未提供日期，使用當前日期
        if date_str is None:
            date_str = datetime.now().strftime('%Y%m%d')
        
        for idx, code in enumerate(stock_codes, 1):
            if self.monitor.stop_requested:
                self.logger.warning(f"[TPEX] 收到停止指令，中斷批次下載（已處理 {idx - 1}/{len(stock_codes)}）")
                break
            self.monitor.set_current('tpex', code)
            self.logger.info(f"[TPEX] [{idx}/{len(stock_codes)}] 正在處理股票: {code}")

            if self.download_stock(code, date_str=date_str):
                self.monitor.record_success('tpex', code)
            else:
                self.monitor.record_failure('tpex', code)
            
            if idx < len(stock_codes):
                time.sleep(delay)
        
        self.monitor.end_crawl('tpex')


class StockCrawlerOrchestrator:
    """股市爬蟲協調器 - 主控制程式"""
    
    def __init__(self):
        self.logger = CrawlerLogger()
        self.monitor = CrawlerMonitor(self.logger)
        self.stock_manager = StockListManager(self.logger)
        
        # 初始化資料庫上傳器
        self.db_uploader = None
        if DB_ENABLED:
            try:
                self.db_uploader = DatabaseUploader(**DB_CONFIG, logger=self.logger)
                if self.db_uploader.connect():
                    self.logger.info(f"✓ 資料庫連線成功: {DB_CONFIG['host']}:{DB_CONFIG['port']}")
                else:
                    self.logger.warning("資料庫連線失敗，將只儲存 CSV 檔案")
                    self.db_uploader = None
            except Exception as e:
                self.logger.warning(f"初始化資料庫失敗: {e}，將只儲存 CSV 檔案")
                self.db_uploader = None
        
        self.twse_crawler = TWSECrawlerWrapper(self.logger, self.monitor, self.db_uploader)
        self.tpex_crawler = TPEXCrawlerWrapper(self.logger, self.monitor, self.db_uploader)
        self.is_running = False
    
    def run_daily_task(self, markets=None, limit=None, date_str=None):
        """
        執行每日爬取任務
        
        Args:
            markets: 要爬取的市場列表 ['twse', 'tpex']，None 表示全部
            limit: 限制每個市場爬取的數量，None 表示全部
            date_str: 指定爬取的日期字串 (YYYYMMDD)，None 表示使用當日
        """
        if self.is_running:
            self.logger.warning("爬蟲正在運行中，請稍後再試")
            return
        
        self.is_running = True
        self.monitor.stop_requested = False
        markets = markets or ['twse', 'tpex']
        
        # 鎖定本次執行的交易日期 (避免跨日造成路徑不一致)
        # 若有指定日期則使用指定日期，否則使用當下日期
        execution_date = date_str if date_str else datetime.now().strftime('%Y%m%d')
        
        self.logger.info("=" * 60)
        self.logger.info(f"每日爬取任務開始 - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        self.logger.info(f"設定交易日期: {execution_date}")
        self.logger.info(f"目標市場: {', '.join([m.upper() for m in markets])}")
        self.logger.info(f"爬取限制: {'全部' if limit is None else f'每市場 {limit} 檔'}")
        self.logger.info("=" * 60)
        
        try:
            # 1. 取得並儲存上市股票清單
            if 'twse' in markets:
                twse_stocks = self.stock_manager.get_twse_stock_list()
                if not twse_stocks.empty:
                    self.stock_manager.save_stock_list(twse_stocks, 'twse')
                    
                    stock_codes = twse_stocks['股票代碼'].tolist()
                    if limit:
                        stock_codes = stock_codes[:limit]
                    
                    self.logger.info(f"\n開始爬取上市股票 ({len(stock_codes)} 檔)...")
                    self.twse_crawler.batch_download(stock_codes, date_str=execution_date)
            
            # 2. 取得並儲存上櫃股票清單
            if 'tpex' in markets:
                tpex_stocks = self.stock_manager.get_tpex_stock_list()
                if not tpex_stocks.empty:
                    self.stock_manager.save_stock_list(tpex_stocks, 'tpex')
                    
                    stock_codes = tpex_stocks['股票代碼'].tolist()
                    if limit:
                        stock_codes = stock_codes[:limit]
                    
                    self.logger.info(f"\n開始爬取上櫃股票 ({len(stock_codes)} 檔)...")
                    self.tpex_crawler.batch_download(stock_codes, date_str=execution_date)
            
            # 3. 印出摘要報告
            self.monitor.print_summary()
            
            # 4. 顯示資料庫統計
            if self.db_uploader:
                self._print_database_statistics()
            
            # 5. 儲存執行報告
            self._save_execution_report()
            
        except Exception as e:
            self.logger.error(f"執行過程發生錯誤: {e}")
            import traceback
            self.logger.error(traceback.format_exc())
        
        finally:
            self.is_running = False
            self.logger.info(f"每日爬取任務結束 - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    def _save_execution_report(self):
        """儲存執行報告"""
        report_file = os.path.join(
            LOG_DIR,
            f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        )
        
        with open(report_file, 'w', encoding='utf-8') as f:
            f.write("=" * 60 + "\n")
            f.write("股市爬蟲執行報告\n")
            f.write(f"執行時間: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write("=" * 60 + "\n\n")
            
            for s in self.monitor.get_summary():
                f.write(f"市場: {s['market']}\n")
                f.write(f"  成功: {s['success']} 檔\n")
                f.write(f"  失敗: {s['failed']} 檔\n")
                f.write(f"  總計: {s['total']} 檔\n")
                f.write(f"  耗時: {s['duration']}\n")
                if s['failed_stocks']:
                    f.write(f"  失敗股票: {', '.join(s['failed_stocks'])}\n")
                f.write("\n")
        
        self.logger.info(f"執行報告已儲存至: {report_file}")
    
    def _print_database_statistics(self):
        """顯示資料庫統計資訊"""
        try:
            stats = self.db_uploader.get_statistics()
            if stats:
                self.logger.info("=" * 60)
                self.logger.info("資料庫統計資訊")
                self.logger.info("=" * 60)
                
                # TWSE 統計
                twse = stats.get('twse', {})
                self.logger.info(f"TWSE 資料:")
                self.logger.info(f"  股票數量: {twse.get('stock_count', 0)} 檔")
                self.logger.info(f"  總記錄數: {twse.get('record_count', 0)} 筆")
                self.logger.info(f"  最新日期: {twse.get('latest_date', 'N/A')}")
                
                # TPEX 統計
                tpex = stats.get('tpex', {})
                self.logger.info(f"TPEX 資料:")
                self.logger.info(f"  股票數量: {tpex.get('stock_count', 0)} 檔")
                self.logger.info(f"  總記錄數: {tpex.get('record_count', 0)} 筆")
                self.logger.info(f"  最新日期: {tpex.get('latest_date', 'N/A')}")
                
                self.logger.info("=" * 60)
        except Exception as e:
            self.logger.debug(f"無法取得資料庫統計: {e}")
    
    def start_scheduler(self, schedule_time="22:00", markets=None, limit=None):
        """
        啟動每日排程
        
        Args:
            schedule_time: 每日執行時間，格式 'HH:MM'（預設 22:00）
            markets: 要爬取的市場
            limit: 限制爬取數量
        """
        self.logger.info("=" * 60)
        self.logger.info("每日自動排程已啟動")
        self.logger.info(f"執行時間: 每日 {schedule_time}")
        self.logger.info(f"目標市場: {', '.join([m.upper() for m in (markets or ['twse', 'tpex'])])}")
        self.logger.info(f"爬取限制: {'全部' if limit is None else f'每市場 {limit} 檔'}")
        self.logger.info("=" * 60)
        self.logger.info("\n程式持續運行中，按 Ctrl+C 可停止排程...")
        
        # 設定每日排程
        schedule.every().day.at(schedule_time).do(
            self.run_daily_task,
            markets=markets,
            limit=limit
        )
        
        # 持續運行
        try:
            while True:
                schedule.run_pending()
                time.sleep(60)
        except KeyboardInterrupt:
            self.logger.info("\n排程已停止")
    
    def run_interactive(self):
        """互動式選單"""
        while True:
            print("\n" + "=" * 60)
            print("台灣股市爬蟲整合系統")
            print("=" * 60)
            print("\n請選擇操作:")
            print("1. 立即執行 - 爬取上市股票 (TWSE)")
            print("2. 立即執行 - 爬取上櫃股票 (TPEX)")
            print("3. 立即執行 - 爬取全部股票 (TWSE + TPEX)")
            print("4. 設定每日自動排程")
            print("5. 僅取得股票清單（不爬取資料）")
            print("6. 查看今日執行狀態")
            print("0. 離開程式")
            
            choice = input("\n請輸入選項: ").strip()
            
            if choice == '1':
                limit = self._ask_limit()
                self.run_daily_task(markets=['twse'], limit=limit)
            
            elif choice == '2':
                limit = self._ask_limit()
                self.run_daily_task(markets=['tpex'], limit=limit)
            
            elif choice == '3':
                limit = self._ask_limit()
                self.run_daily_task(markets=['twse', 'tpex'], limit=limit)
            
            elif choice == '4':
                self._setup_scheduler()
            
            elif choice == '5':
                self._get_stock_lists_only()
            
            elif choice == '6':
                self._show_today_status()
            
            elif choice == '0':
                print("\n感謝使用，再見！")
                break
            
            else:
                print("無效的選項，請重新輸入")
    
    def _ask_limit(self):
        """詢問爬取數量限制"""
        limit_input = input("請輸入爬取數量限制（按 Enter 爬取全部）: ").strip()
        return int(limit_input) if limit_input.isdigit() else None
    
    def _setup_scheduler(self):
        """設定排程"""
        print("\n--- 設定每日自動排程 ---")
        
        print("\n選擇要爬取的市場：")
        print("1. 上市股票 (TWSE)")
        print("2. 上櫃股票 (TPEX)")
        print("3. 全部股票")
        market_choice = input("請輸入選項 (1-3，預設3): ").strip() or '3'
        
        markets = {
            '1': ['twse'],
            '2': ['tpex'],
            '3': ['twse', 'tpex']
        }.get(market_choice, ['twse', 'tpex'])
        
        schedule_time = input("請輸入每日執行時間 (格式 HH:MM，預設 22:00): ").strip() or "22:00"
        limit = self._ask_limit()
        
        # 詢問是否立即執行一次
        run_now = input("是否立即執行一次？(y/n，預設 n): ").strip().lower()
        if run_now == 'y':
            self.run_daily_task(markets=markets, limit=limit)
        
        # 啟動排程
        self.start_scheduler(schedule_time=schedule_time, markets=markets, limit=limit)
    
    def _get_stock_lists_only(self):
        """僅取得股票清單"""
        print("\n--- 取得股票清單 ---")
        
        twse_stocks = self.stock_manager.get_twse_stock_list()
        if not twse_stocks.empty:
            self.stock_manager.save_stock_list(twse_stocks, 'twse')
            print(f"上市股票: {len(twse_stocks)} 檔")
        
        tpex_stocks = self.stock_manager.get_tpex_stock_list()
        if not tpex_stocks.empty:
            self.stock_manager.save_stock_list(tpex_stocks, 'tpex')
            print(f"上櫃股票: {len(tpex_stocks)} 檔")
        
        # 合併並儲存全部
        all_stocks = pd.concat([twse_stocks, tpex_stocks], ignore_index=True)
        if not all_stocks.empty:
            self.stock_manager.save_stock_list(all_stocks, 'all')
            print(f"全部股票: {len(all_stocks)} 檔")
    
    def _show_today_status(self):
        """顯示今日執行狀態"""
        print("\n--- 今日執行狀態 ---")
        
        # 檢查今日日誌
        today = datetime.now().strftime('%Y%m%d')
        log_file = os.path.join(LOG_DIR, f"crawler_{today}.log")
        
        if os.path.exists(log_file):
            print(f"日誌檔案: {log_file}")
            
            # 讀取最後幾行
            with open(log_file, 'r', encoding='utf-8') as f:
                lines = f.readlines()
                print(f"總日誌行數: {len(lines)}")
                print("\n最近 10 筆記錄:")
                print("-" * 40)
                for line in lines[-10:]:
                    print(line.strip())
        else:
            print("今日尚無執行記錄")
        
        # 檢查今日輸出檔案
        print("\n--- 今日輸出檔案 ---")
        for market in ['twse', 'tpex']:
            market_dir = os.path.join(OUTPUT_DIR, market)
            today_files = [f for f in os.listdir(market_dir) if today in f]
            print(f"{market.upper()}: {len(today_files)} 個檔案")


def main():
    """主程式入口"""
    orchestrator = StockCrawlerOrchestrator()
    
    # 檢查命令列參數
    if len(sys.argv) > 1:
        arg = sys.argv[1].lower()
        
        if arg == '--run':
            # 立即執行全部爬取
            # 支援 --run [limit] [date_str] 格式
            limit = None
            date_str = None
            
            if len(sys.argv) > 2:
                # 嘗試解析第一個參數
                val = sys.argv[2]
                if val.isdigit() and len(val) < 8:  # 假設限制數量小於 8 位數，日期是 8 位數
                    limit = int(val)
                    if len(sys.argv) > 3:
                        date_str = sys.argv[3]
                elif len(val) == 8 and val.isdigit():  # 日期格式 YYYYMMDD
                    date_str = val
                    
            orchestrator.run_daily_task(limit=limit, date_str=date_str)
        
        elif arg == '--twse':
            # 只執行 TWSE
            limit = int(sys.argv[2]) if len(sys.argv) > 2 else None
            orchestrator.run_daily_task(markets=['twse'], limit=limit)
        
        elif arg == '--tpex':
            # 只執行 TPEX
            limit = int(sys.argv[2]) if len(sys.argv) > 2 else None
            orchestrator.run_daily_task(markets=['tpex'], limit=limit)
        
        elif arg == '--schedule':
            # 啟動排程
            schedule_time = sys.argv[2] if len(sys.argv) > 2 else "22:00"
            orchestrator.start_scheduler(schedule_time=schedule_time)
        
        elif arg == '--help':
            print("""
台灣股市爬蟲整合系統 - 使用說明

用法:
    python main.py              互動式選單
    python main.py --run [n]    立即執行全部爬取，n 為數量限制
    python main.py --twse [n]   只爬取上市股票
    python main.py --tpex [n]   只爬取上櫃股票
    python main.py --schedule [HH:MM]  啟動每日排程（預設 22:00）
    python main.py --help       顯示此說明

範例:
    python main.py --run 10     爬取每個市場前 10 檔股票
    python main.py --schedule 21:30  每日 21:30 自動執行
            """)
        else:
            print(f"未知的參數: {arg}")
            print("使用 --help 查看說明")
    else:
        # 互動式選單
        orchestrator.run_interactive()


if __name__ == "__main__":
    main()
