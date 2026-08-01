"""
資料庫上傳模組
功能：將爬取的股票資料上傳到 PostgreSQL 資料庫
"""

import os
import psycopg2
from psycopg2.extras import execute_values
import pandas as pd
from datetime import datetime
import logging


class DatabaseUploader:
    """資料庫上傳器"""
    
    def __init__(self, host='localhost', port=5432, database='postgres',
                 user='postgres', password='', logger=None):
        """
        初始化資料庫連線
        
        Args:
            host: 資料庫主機位址
            port: 資料庫連接埠
            database: 資料庫名稱
            user: 資料庫使用者
            password: 資料庫密碼
            logger: 日誌記錄器
        """
        self.host = host
        self.port = port
        self.database = database
        self.user = user
        self.password = password
        self.logger = logger or logging.getLogger(__name__)
        self.conn = None
        
    def connect(self):
        """建立資料庫連線"""
        try:
            if self.conn is None or self.conn.closed:
                self.conn = psycopg2.connect(
                    host=self.host,
                    port=self.port,
                    database=self.database,
                    user=self.user,
                    password=self.password,
                    connect_timeout=10
                )
                self.logger.debug(f"資料庫連線成功: {self.host}:{self.port}/{self.database}")
            return True
        except Exception as e:
            self.logger.error(f"資料庫連線失敗: {e}")
            return False
    
    def close(self):
        """關閉資料庫連線"""
        if self.conn and not self.conn.closed:
            self.conn.close()
            self.logger.debug("資料庫連線已關閉")
    
    def upload_twse_data(self, stock_code, csv_file):
        """
        上傳 TWSE 券商買賣資料到資料庫（使用與 TPEX 相同的表結構）
        
        Args:
            stock_code: 股票代碼
            csv_file: CSV 檔案路徑
            
        Returns:
            上傳的記錄數量，失敗返回 -1
        """
        try:
            # 優先使用格式化版本
            formatted_file = csv_file.replace('.csv', '_formatted.csv')
            if os.path.exists(formatted_file):
                csv_file = formatted_file
            
            if not os.path.exists(csv_file):
                self.logger.warning(f"檔案不存在: {csv_file}")
                return -1
            
            # 讀取 CSV 檔案
            df = pd.read_csv(csv_file, encoding='utf-8')
            
            if df.empty:
                self.logger.warning(f"CSV 檔案為空: {csv_file}")
                return 0
            
            # 確保連線
            if not self.connect():
                return -1
            
            cur = self.conn.cursor()
            
            # 準備資料 - TWSE 格式化資料與 TPEX 相同
            records = []
            for _, row in df.iterrows():
                try:
                    record = (
                        stock_code,
                        pd.to_datetime(row['trade_date']).date() if 'trade_date' in df.columns else None,
                        str(row['broker_id']) if 'broker_id' in df.columns else None,
                        str(row['broker_name']) if 'broker_name' in df.columns else None,
                        int(row['total_buy']) if 'total_buy' in df.columns and pd.notna(row['total_buy']) else 0,
                        int(row['total_sell']) if 'total_sell' in df.columns and pd.notna(row['total_sell']) else 0,
                        int(row['buy_sell_diff']) if 'buy_sell_diff' in df.columns and pd.notna(row['buy_sell_diff']) else 0,
                    )
                    records.append(record)
                except Exception as e:
                    self.logger.debug(f"跳過無效記錄: {e}")
                    continue
            
            if not records:
                self.logger.warning(f"沒有有效的記錄可上傳: {csv_file}")
                return 0
            
            # 使用 TPEX 表儲存（因為都是券商買賣資料）
            insert_query = """
                INSERT INTO tpex_broker_data 
                (stock_code, trade_date, broker_id, broker_name, buy_volume, sell_volume, net_volume)
                VALUES %s
                ON CONFLICT (stock_code, trade_date, broker_id) 
                DO UPDATE SET
                    broker_name = EXCLUDED.broker_name,
                    buy_volume = EXCLUDED.buy_volume,
                    sell_volume = EXCLUDED.sell_volume,
                    net_volume = EXCLUDED.net_volume,
                    created_at = CURRENT_TIMESTAMP
            """
            
            execute_values(cur, insert_query, records)
            self.conn.commit()
            
            self.logger.info(f"✓ TWSE {stock_code} 上傳成功: {len(records)} 筆記錄")
            
            # 記錄爬取歷史
            self._record_crawl_history(cur, 'TWSE', stock_code, 'SUCCESS', len(records))
            self.conn.commit()
            
            cur.close()
            return len(records)
            
        except Exception as e:
            self.logger.error(f"TWSE {stock_code} 上傳失敗: {e}")
            if self.conn and not self.conn.closed:
                self.conn.rollback()
                cur = self.conn.cursor()
                self._record_crawl_history(cur, 'TWSE', stock_code, 'FAILED', 0, str(e))
                self.conn.commit()
                cur.close()
            return -1
    
    def upload_tpex_data(self, stock_code, csv_file):
        """
        上傳 TPEX 券商買賣資料到資料庫
        
        Args:
            stock_code: 股票代碼
            csv_file: CSV 檔案路徑
            
        Returns:
            上傳的記錄數量，失敗返回 -1
        """
        try:
            if not os.path.exists(csv_file):
                self.logger.warning(f"檔案不存在: {csv_file}")
                return -1
            
            # 讀取 CSV 檔案
            df = pd.read_csv(csv_file, encoding='utf-8')
            
            if df.empty:
                self.logger.warning(f"CSV 檔案為空: {csv_file}")
                return 0
            
            # 確保連線
            if not self.connect():
                return -1
            
            cur = self.conn.cursor()
            
            # 準備資料
            records = []
            for _, row in df.iterrows():
                try:
                    record = (
                        stock_code,
                        pd.to_datetime(row['trade_date']).date() if 'trade_date' in df.columns else None,
                        str(row['broker_id']) if 'broker_id' in df.columns else None,
                        str(row['broker_name']) if 'broker_name' in df.columns else None,
                        int(row['total_buy']) if 'total_buy' in df.columns and pd.notna(row['total_buy']) else 0,
                        int(row['total_sell']) if 'total_sell' in df.columns and pd.notna(row['total_sell']) else 0,
                        int(row['buy_sell_diff']) if 'buy_sell_diff' in df.columns and pd.notna(row['buy_sell_diff']) else 0,
                    )
                    records.append(record)
                except Exception as e:
                    self.logger.debug(f"跳過無效記錄: {e}")
                    continue
            
            if not records:
                self.logger.warning(f"沒有有效的記錄可上傳: {csv_file}")
                return 0
            
            # 批次插入（有衝突則更新）
            insert_query = """
                INSERT INTO tpex_broker_data 
                (stock_code, trade_date, broker_id, broker_name, buy_volume, sell_volume, net_volume)
                VALUES %s
                ON CONFLICT (stock_code, trade_date, broker_id) 
                DO UPDATE SET
                    broker_name = EXCLUDED.broker_name,
                    buy_volume = EXCLUDED.buy_volume,
                    sell_volume = EXCLUDED.sell_volume,
                    net_volume = EXCLUDED.net_volume,
                    created_at = CURRENT_TIMESTAMP
            """
            
            execute_values(cur, insert_query, records)
            self.conn.commit()
            
            self.logger.info(f"✓ TPEX {stock_code} 上傳成功: {len(records)} 筆記錄")
            
            # 記錄爬取歷史
            self._record_crawl_history(cur, 'TPEX', stock_code, 'SUCCESS', len(records))
            self.conn.commit()
            
            cur.close()
            return len(records)
            
        except Exception as e:
            self.logger.error(f"TPEX {stock_code} 上傳失敗: {e}")
            if self.conn and not self.conn.closed:
                self.conn.rollback()
                cur = self.conn.cursor()
                self._record_crawl_history(cur, 'TPEX', stock_code, 'FAILED', 0, str(e))
                self.conn.commit()
                cur.close()
            return -1
    
    def _record_crawl_history(self, cursor, market, stock_code, status, records_count, error_message=None):
        """記錄爬取歷史"""
        try:
            cursor.execute("""
                INSERT INTO crawl_history 
                (market, stock_code, crawl_date, status, records_count, error_message)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (market, stock_code, datetime.now(), status, records_count, error_message))
        except Exception as e:
            self.logger.debug(f"記錄爬取歷史失敗: {e}")
    
    def get_latest_date(self, market, stock_code):
        """
        取得股票最新的資料日期
        
        Args:
            market: 市場 (TWSE/TPEX)
            stock_code: 股票代碼
            
        Returns:
            最新日期或 None
        """
        try:
            if not self.connect():
                return None
            
            cur = self.conn.cursor()
            
            if market.upper() == 'TWSE':
                cur.execute("""
                    SELECT MAX(trade_date) 
                    FROM twse_stock_data 
                    WHERE stock_code = %s
                """, (stock_code,))
            else:
                cur.execute("""
                    SELECT MAX(trade_date) 
                    FROM tpex_broker_data 
                    WHERE stock_code = %s
                """, (stock_code,))
            
            result = cur.fetchone()
            cur.close()
            
            return result[0] if result and result[0] else None
            
        except Exception as e:
            self.logger.error(f"查詢最新日期失敗: {e}")
            return None
    
    def get_statistics(self):
        """取得資料庫統計資訊"""
        try:
            if not self.connect():
                return None
            
            cur = self.conn.cursor()
            
            stats = {}
            
            # TWSE 和 TPEX 的券商資料都存在 tpex_broker_data 表中
            # 使用 crawl_history 來區分市場
            
            # TWSE 統計（從 crawl_history 和 tpex_broker_data 聯合查詢）
            cur.execute("""
                SELECT 
                    COUNT(DISTINCT tbd.stock_code) as stock_count,
                    COUNT(*) as record_count,
                    MAX(tbd.trade_date) as latest_date,
                    MIN(tbd.trade_date) as earliest_date
                FROM tpex_broker_data tbd
                INNER JOIN (
                    SELECT DISTINCT stock_code 
                    FROM crawl_history 
                    WHERE market = 'TWSE' AND status = 'SUCCESS'
                ) ch ON tbd.stock_code = ch.stock_code
            """)
            result = cur.fetchone()
            stats['twse'] = {
                'stock_count': result[0] or 0,
                'record_count': result[1] or 0,
                'latest_date': result[2],
                'earliest_date': result[3]
            }
            
            # TPEX 統計（從 crawl_history 和 tpex_broker_data 聯合查詢）
            cur.execute("""
                SELECT 
                    COUNT(DISTINCT tbd.stock_code) as stock_count,
                    COUNT(*) as record_count,
                    MAX(tbd.trade_date) as latest_date,
                    MIN(tbd.trade_date) as earliest_date
                FROM tpex_broker_data tbd
                INNER JOIN (
                    SELECT DISTINCT stock_code 
                    FROM crawl_history 
                    WHERE market = 'TPEX' AND status = 'SUCCESS'
                ) ch ON tbd.stock_code = ch.stock_code
            """)
            result = cur.fetchone()
            stats['tpex'] = {
                'stock_count': result[0] or 0,
                'record_count': result[1] or 0,
                'latest_date': result[2],
                'earliest_date': result[3]
            }
            
            # 爬取歷史統計
            cur.execute("""
                SELECT 
                    market,
                    COUNT(*) as total_crawls,
                    SUM(CASE WHEN status = 'SUCCESS' THEN 1 ELSE 0 END) as success_count,
                    SUM(CASE WHEN status = 'FAILED' THEN 1 ELSE 0 END) as failed_count
                FROM crawl_history
                GROUP BY market
            """)
            stats['crawl_history'] = {row[0]: {
                'total': row[1],
                'success': row[2],
                'failed': row[3]
            } for row in cur.fetchall()}
            
            cur.close()
            return stats
            
        except Exception as e:
            self.logger.error(f"查詢統計資訊失敗: {e}")
            return None
    
    def __enter__(self):
        """支援 with 語法"""
        self.connect()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """支援 with 語法"""
        self.close()
