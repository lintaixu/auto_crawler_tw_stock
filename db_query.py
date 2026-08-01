#!/usr/bin/env python3
"""
資料庫查詢工具
快速查看爬蟲資料庫中的統計資訊
"""

import os
import json
import psycopg2
from datetime import datetime
import sys

# 資料庫設定：從 db_config.json 讀取（範本見 db_config.example.json）
_CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "db_config.json")
try:
    with open(_CONFIG_FILE, "r", encoding="utf-8") as _f:
        DB_CONFIG = json.load(_f)
except (FileNotFoundError, json.JSONDecodeError):
    print("找不到 db_config.json，請複製 db_config.example.json 並填入資料庫連線資訊")
    sys.exit(1)


def print_statistics():
    """顯示資料庫統計資訊"""
    try:
        conn = psycopg2.connect(**DB_CONFIG)
        cur = conn.cursor()
        
        print("=" * 70)
        print("股市爬蟲資料庫統計")
        print(f"查詢時間: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("=" * 70)
        
        # 券商買賣資料統計
        print("\n【券商買賣資料】")
        cur.execute("""
            SELECT 
                stock_code,
                COUNT(DISTINCT trade_date) as trading_days,
                COUNT(*) as total_records,
                MAX(trade_date) as latest_date,
                SUM(buy_volume) as total_buy,
                SUM(sell_volume) as total_sell
            FROM tpex_broker_data
            GROUP BY stock_code
            ORDER BY stock_code
        """)
        
        results = cur.fetchall()
        if results:
            print(f"\n{'股票代碼':<10} {'交易日數':<10} {'總記錄數':<12} {'最新日期':<12} {'總買進':<15} {'總賣出':<15}")
            print("-" * 85)
            for row in results:
                print(f"{row[0]:<10} {row[1]:<10} {row[2]:<12} {str(row[3]):<12} {row[4]:<15,} {row[5]:<15,}")
            print(f"\n總計: {len(results)} 檔股票")
        else:
            print("  (無資料)")
        
        # 爬取歷史統計
        print("\n【爬取歷史統計】")
        cur.execute("""
            SELECT 
                market,
                COUNT(*) as total_crawls,
                SUM(CASE WHEN status = 'SUCCESS' THEN 1 ELSE 0 END) as success_count,
                SUM(CASE WHEN status = 'FAILED' THEN 1 ELSE 0 END) as failed_count,
                MAX(crawl_date) as latest_crawl
            FROM crawl_history
            GROUP BY market
            ORDER BY market
        """)
        
        results = cur.fetchall()
        if results:
            print(f"\n{'市場':<10} {'總次數':<10} {'成功':<10} {'失敗':<10} {'最後爬取時間'}")
            print("-" * 60)
            for row in results:
                print(f"{row[0]:<10} {row[1]:<10} {row[2]:<10} {row[3]:<10} {row[4].strftime('%Y-%m-%d %H:%M')}")
        else:
            print("  (無資料)")
        
        # 最近爬取記錄
        print("\n【最近 10 次爬取記錄】")
        cur.execute("""
            SELECT market, stock_code, crawl_date, status, records_count, error_message
            FROM crawl_history
            ORDER BY crawl_date DESC
            LIMIT 10
        """)
        
        results = cur.fetchall()
        if results:
            print(f"\n{'時間':<18} {'市場':<8} {'股票':<8} {'狀態':<10} {'記錄數':<10} {'錯誤訊息'}")
            print("-" * 90)
            for row in results:
                error = (row[5][:30] + '...') if row[5] else ''
                print(f"{row[2].strftime('%Y-%m-%d %H:%M'):<18} {row[0]:<8} {row[1]:<8} {row[3]:<10} {row[4] or 0:<10} {error}")
        else:
            print("  (無資料)")
        
        # 今日爬取統計
        print("\n【今日爬取統計】")
        cur.execute("""
            SELECT 
                market,
                COUNT(*) as crawls,
                SUM(CASE WHEN status = 'SUCCESS' THEN 1 ELSE 0 END) as success,
                SUM(CASE WHEN status = 'FAILED' THEN 1 ELSE 0 END) as failed,
                SUM(records_count) as total_records
            FROM crawl_history
            WHERE DATE(crawl_date) = CURRENT_DATE
            GROUP BY market
            ORDER BY market
        """)
        
        results = cur.fetchall()
        if results:
            print(f"\n{'市場':<10} {'爬取次數':<12} {'成功':<10} {'失敗':<10} {'總記錄數'}")
            print("-" * 60)
            for row in results:
                print(f"{row[0]:<10} {row[1]:<12} {row[2]:<10} {row[3]:<10} {row[4] or 0}")
        else:
            print("  今日尚無爬取記錄")
        
        print("\n" + "=" * 70)
        
        cur.close()
        conn.close()
        
    except Exception as e:
        print(f"錯誤: {e}")
        import traceback
        traceback.print_exc()


def print_stock_detail(stock_code):
    """顯示特定股票的詳細資料"""
    try:
        conn = psycopg2.connect(**DB_CONFIG)
        cur = conn.cursor()
        
        print("=" * 70)
        print(f"股票 {stock_code} 詳細資料")
        print("=" * 70)
        
        cur.execute("""
            SELECT trade_date, broker_id, broker_name, buy_volume, sell_volume, net_volume
            FROM tpex_broker_data
            WHERE stock_code = %s
            ORDER BY trade_date DESC, net_volume DESC
            LIMIT 20
        """, (stock_code,))
        
        results = cur.fetchall()
        if results:
            print(f"\n{'日期':<12} {'券商代號':<10} {'券商名稱':<20} {'買進':<12} {'賣出':<12} {'買賣超':<12}")
            print("-" * 90)
            for row in results:
                print(f"{str(row[0]):<12} {row[1]:<10} {row[2]:<20} {row[3]:<12,} {row[4]:<12,} {row[5]:<12,}")
        else:
            print(f"\n  找不到股票 {stock_code} 的資料")
        
        print("\n" + "=" * 70)
        
        cur.close()
        conn.close()
        
    except Exception as e:
        print(f"錯誤: {e}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        # 查詢特定股票
        stock_code = sys.argv[1]
        print_stock_detail(stock_code)
    else:
        # 顯示統計資訊
        print_statistics()
