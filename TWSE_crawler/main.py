"""
台灣證券交易所上市股票每日收盤行情爬蟲程式
功能：
1. 進入 https://bsr.twse.com.tw/bshtm/ 網站
2. 輸入上市股票代號
3. 自動辨識五位數圖像驗證碼
4. 下載此股票的 .csv 檔案

此模組供主程式 (main.py) 調用使用
"""

import os
import requests
from bs4 import BeautifulSoup
import cv2
import numpy as np
import pandas as pd
from keras.models import load_model
from preprocessBatch import preprocessing
from utilities import one_hot_decoding
import time
from datetime import datetime
import re


class TWSECrawler:
    def __init__(self, download_dir=None):
        """
        初始化 TWSE 爬蟲
        
        Args:
            download_dir: 下載目錄，預設為 'downloads'
        """
        self.base_url = "https://bsr.twse.com.tw/bshtm/"
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7',
        })
        
        # 驗證碼辨識相關設定
        self.allowed_chars = 'ACDEFGHJKLNPQRTUVXYZ2346789'
        self.model = None
        self.captcha_folder = "captcha_images/"
        
        # 下載目錄設定
        self.download_dir = download_dir or "downloads"
        
        # 確保資料夾存在
        os.makedirs(self.captcha_folder, exist_ok=True)
        os.makedirs(self.download_dir, exist_ok=True)
    
    def set_download_dir(self, download_dir):
        """設定下載目錄"""
        self.download_dir = download_dir
        os.makedirs(self.download_dir, exist_ok=True)
    
    def load_captcha_model(self):
        """載入驗證碼辨識模型"""
        if self.model is None:
            print("載入驗證碼辨識模型...")
            # 使用 compile=False 避免舊版優化器參數相容性問題
            self.model = load_model("twse_cnn_model.hdf5", compile=False)
            # 重新編譯模型
            self.model.compile(loss='categorical_crossentropy', optimizer='Adamax', metrics=['accuracy'])
            print("模型載入完成！")
    
    def get_captcha_image(self):
        """取得驗證碼圖片"""
        menu_url = self.base_url + "bsMenu.aspx"
        
        try:
            response = self.session.get(menu_url)
            response.raise_for_status()
            
            # 解析頁面取得驗證碼圖片 URL
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # 尋找驗證碼圖片 (src 包含 CaptchaImage.aspx)
            captcha_img = soup.find('img', src=lambda x: x and 'CaptchaImage' in x)
            
            if captcha_img is None:
                print("無法找到驗證碼圖片元素")
                return None, None
            
            captcha_img_url = self.base_url + captcha_img.get('src')
            
            # 下載驗證碼圖片
            img_response = self.session.get(captcha_img_url)
            img_response.raise_for_status()
            
            # 儲存驗證碼圖片
            captcha_path = os.path.join(self.captcha_folder, "captcha.png")
            with open(captcha_path, 'wb') as f:
                f.write(img_response.content)
            
            print(f"驗證碼圖片已儲存至: {captcha_path}")
            return captcha_path, response
            
        except requests.RequestException as e:
            print(f"取得驗證碼失敗: {e}")
            return None, None
    
    def recognize_captcha(self, captcha_path):
        """辨識驗證碼"""
        self.load_captcha_model()
        
        # 預處理圖片
        processed_path = os.path.join(self.captcha_folder, "processed.jpg")
        preprocessing(captcha_path, processed_path)
        
        # 確認處理後的圖片存在
        if not os.path.exists(processed_path):
            print("圖片預處理失敗")
            return None
        
        # 進行預測
        img = cv2.imread(processed_path)
        if img is None:
            print("無法讀取處理後的圖片")
            return None
        
        train_data = np.stack([np.array(img) / 255.0])
        prediction = self.model.predict(train_data, verbose=0)
        
        # 解碼結果
        captcha_result = one_hot_decoding(prediction, self.allowed_chars)
        print(f"驗證碼辨識結果: {captcha_result}")
        
        # 清理暫存的驗證碼圖片
        self.cleanup_captcha_files(captcha_path, processed_path)
        
        return captcha_result
    
    def cleanup_captcha_files(self, *file_paths):
        """清理暫存的驗證碼圖片檔案"""
        for file_path in file_paths:
            try:
                if file_path and os.path.exists(file_path):
                    os.remove(file_path)
            except OSError:
                pass
    
    def format_csv_for_database(self, csv_file, stock_code):
        """
        將下載的CSV檔案轉換成資料庫需要的格式
        
        Args:
            csv_file: 原始CSV檔案路徑
            stock_code: 股票代號
        
        Returns:
            str: 格式化後的CSV檔案路徑
        """
        try:
            print(f"開始格式化 {csv_file}...")
            
            # 讀取原始CSV (TWSE格式可能包含多行標題)
            with open(csv_file, 'r', encoding='utf-8-sig') as f:
                lines = f.readlines()
            
            # 跳過標題行，找到實際資料開始的位置
            data_start = 0
            for i, line in enumerate(lines):
                if '序號' in line and '券商' in line:
                    data_start = i + 1
                    break
            
            # 讀取資料
            df = pd.read_csv(csv_file, skiprows=data_start, encoding='utf-8-sig')
            
            # 檢查是否為空或格式不正確
            if df.empty or len(df.columns) < 4:
                print(f"CSV檔案格式不正確或為空")
                return None
            
            # TWSE的格式通常是：序號,券商,價格,買進股數,賣出股數 (可能有兩組)
            # 清理欄位名稱
            df.columns = df.columns.str.strip()
            
            # 處理可能的雙欄位格式（有些檔案有多組資料）
            if len(df.columns) > 10:  # 雙欄位格式
                # 取第一組資料
                df = df.iloc[:, :5]
                df.columns = ['序號', '券商', '價格', '買進股數', '賣出股數']
            
            # 移除空白行和無效資料
            df = df.dropna(subset=['券商'])
            df = df[df['券商'].astype(str).str.strip() != '']
            
            # 提取券商代碼和名稱
            if '券商' in df.columns:
                # 券商格式通常是 "1020合　　庫" 或 "1020 合庫"
                df['券商'] = df['券商'].astype(str).str.strip()
                
                # 使用正則表達式分割券商代碼和名稱
                def split_broker(broker_str):
                    # 匹配開頭的數字或字母代碼
                    match = re.match(r'^([A-Za-z0-9]+)\s*(.+)$', broker_str)
                    if match:
                        return match.group(1), match.group(2).strip()
                    return broker_str, broker_str
                
                df[['broker_id', 'broker_name']] = df['券商'].apply(
                    lambda x: pd.Series(split_broker(x))
                )
            
            # 確保數值欄位為數值類型
            numeric_cols = ['價格', '買進股數', '賣出股數']
            for col in numeric_cols:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors='coerce')
            
            # 填充 NaN 值為 0
            df = df.fillna(0)
            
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
                formatted_file = os.path.join(self.download_dir, f"{stock_code}_formatted.csv")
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
    
    def download_stock_csv(self, stock_code, max_retries=5, format_output=True):
        """
        下載股票的 CSV 檔案
        
        Args:
            stock_code: 股票代號 (例如: "2330")
            max_retries: 最大重試次數
            format_output: 是否自動格式化輸出檔案
        
        Returns:
            bool: 是否成功下載
        """
        print(f"\n開始下載股票 {stock_code} 的資料...")
        
        for attempt in range(1, max_retries + 1):
            print(f"\n第 {attempt} 次嘗試...")
            
            # 1. 取得驗證碼圖片
            captcha_path, page_response = self.get_captcha_image()
            if captcha_path is None:
                print("無法取得驗證碼，重試中...")
                time.sleep(1)
                continue
            
            # 2. 辨識驗證碼
            captcha_code = self.recognize_captcha(captcha_path)
            if captcha_code is None:
                print("驗證碼辨識失敗，重試中...")
                time.sleep(1)
                continue
            
            # 3. 發送表單請求
            try:
                # 解析頁面取得必要的隱藏欄位
                soup = BeautifulSoup(page_response.text, 'html.parser')
                
                # 取得 ViewState 等隱藏欄位
                viewstate = soup.find('input', {'name': '__VIEWSTATE'})
                viewstate_value = viewstate.get('value', '') if viewstate else ''
                
                eventvalidation = soup.find('input', {'name': '__EVENTVALIDATION'})
                eventvalidation_value = eventvalidation.get('value', '') if eventvalidation else ''
                
                viewstategenerator = soup.find('input', {'name': '__VIEWSTATEGENERATOR'})
                viewstategenerator_value = viewstategenerator.get('value', '') if viewstategenerator else ''
                
                # 準備表單資料
                form_data = {
                    '__VIEWSTATE': viewstate_value,
                    '__VIEWSTATEGENERATOR': viewstategenerator_value,
                    '__EVENTVALIDATION': eventvalidation_value,
                    'RadioButton_Normal': 'RadioButton_Normal',
                    'TextBox_Stkno': stock_code,
                    'CaptchaControl1': captcha_code,
                    'btnOK': '查詢'
                }
                
                # 發送 POST 請求
                submit_url = self.base_url + "bsMenu.aspx"
                response = self.session.post(submit_url, data=form_data)
                response.raise_for_status()
                
                # 解析回應頁面
                result_soup = BeautifulSoup(response.text, 'html.parser')
                
                # 檢查錯誤訊息
                error_msg = result_soup.find('span', id='Label_ErrorMsg')
                if error_msg and '驗證碼錯誤' in error_msg.text:
                    print("驗證碼錯誤，重試中...")
                    time.sleep(1)
                    continue
                
                if '查無' in response.text or '無此' in response.text:
                    print(f"查無股票代號 {stock_code} 的資料")
                    return False
                
                # 4. 檢查 sp_Files 是否有資料
                sp_files = result_soup.find('span', id='sp_Files')
                if sp_files and sp_files.text.strip():
                    file_links = sp_files.find_all('a')
                    for link in file_links:
                        href = link.get('href', '')
                        if '.csv' in href.lower() or 'csv' in link.text.lower():
                            csv_url = self.base_url + href if not href.startswith('http') else href
                            csv_response = self.session.get(csv_url)
                            csv_response.raise_for_status()
                            
                            csv_filename = os.path.join(self.download_dir, f"{stock_code}.csv")
                            csv_response.encoding = 'big5'
                            with open(csv_filename, 'w', encoding='utf-8-sig') as f:
                                f.write(csv_response.text)
                            
                            print(f"成功下載 CSV 檔案: {csv_filename}")
                            
                            # 格式化CSV檔案
                            if format_output:
                                self.format_csv_for_database(csv_filename, stock_code)
                            
                            return True
                
                # 嘗試從 bsT00.aspx 取得資料
                data_url = self.base_url + "bsT00.aspx"
                data_response = self.session.get(data_url)
                
                if data_response.status_code == 200 and len(data_response.text.strip()) > 300:
                    data_soup = BeautifulSoup(data_response.text, 'html.parser')
                    
                    csv_link = data_soup.find('a', href=lambda x: x and '.csv' in x.lower())
                    if csv_link:
                        csv_url = self.base_url + csv_link.get('href')
                        csv_response = self.session.get(csv_url)
                        csv_response.raise_for_status()
                        
                        csv_filename = os.path.join(self.download_dir, f"{stock_code}.csv")
                        with open(csv_filename, 'wb') as f:
                            f.write(csv_response.content)
                        
                        print(f"成功下載 CSV 檔案: {csv_filename}")
                        
                        # 格式化CSV檔案
                        if format_output:
                            self.format_csv_for_database(csv_filename, stock_code)
                        
                        return True
                    
                    tables = data_soup.find_all('table')
                    if tables:
                        html_filename = os.path.join(self.download_dir, f"{stock_code}_data.html")
                        with open(html_filename, 'w', encoding='utf-8') as f:
                            f.write(data_response.text)
                        print(f"已儲存資料頁面至: {html_filename}")
                        return True
                
                # 嘗試從 bsContent.aspx 取得資料
                content_url = self.base_url + "bsContent.aspx"
                content_response = self.session.get(content_url)
                
                if content_response.status_code == 200 and len(content_response.text.strip()) > 100:
                    content_text = content_response.text.strip()
                    
                    if ',' in content_text and not content_text.startswith('<!DOCTYPE') and not content_text.startswith('<html'):
                        csv_filename = os.path.join(self.download_dir, f"{stock_code}.csv")
                        
                        try:
                            content_response.encoding = 'big5'
                            csv_content = content_response.text
                        except:
                            csv_content = content_text
                        
                        with open(csv_filename, 'w', encoding='utf-8-sig') as f:
                            f.write(csv_content)
                        
                        print(f"成功下載 CSV 檔案: {csv_filename}")
                        
                        # 格式化CSV檔案
                        if format_output:
                            self.format_csv_for_database(csv_filename, stock_code)
                        
                        return True
                    
                    content_soup = BeautifulSoup(content_text, 'html.parser')
                    
                    csv_link = content_soup.find('a', href=lambda x: x and '.csv' in x.lower())
                    if csv_link:
                        csv_url = self.base_url + csv_link.get('href')
                        csv_response = self.session.get(csv_url)
                        csv_response.raise_for_status()
                        
                        csv_filename = os.path.join(self.download_dir, f"{stock_code}.csv")
                        with open(csv_filename, 'wb') as f:
                            f.write(csv_response.content)
                        
                        print(f"成功下載 CSV 檔案: {csv_filename}")
                        
                        # 格式化CSV檔案
                        if format_output:
                            self.format_csv_for_database(csv_filename, stock_code)
                        
                        return True
                    
                    html_filename = os.path.join(self.download_dir, f"{stock_code}_content.html")
                    with open(html_filename, 'w', encoding='utf-8') as f:
                        f.write(content_text)
                    print(f"已儲存內容頁面至: {html_filename}")
                    
                    sp_html = content_soup.find('span', id='sp_HtmlCode')
                    if sp_html and sp_html.text.strip():
                        print("找到股票資料，正在處理...")
                        return True
                    
                print("未找到資料，可能驗證碼辨識錯誤")
                
            except requests.RequestException as e:
                print(f"請求失敗: {e}")
                time.sleep(1)
                continue
        
        print(f"已達最大重試次數 ({max_retries})，下載失敗")
        return False
    
    def download_multiple_stocks(self, stock_codes, delay=2):
        """
        批次下載多個股票的 CSV 檔案
        
        Args:
            stock_codes: 股票代號列表
            delay: 每次下載間隔秒數
        
        Returns:
            dict: 下載結果 {stock_code: success}
        """
        results = {}
        for stock_code in stock_codes:
            success = self.download_stock_csv(stock_code)
            results[stock_code] = success
            time.sleep(delay)
        
        return results


# 提供給主程式使用的便捷函數
def create_crawler(download_dir=None):
    """建立爬蟲實例"""
    return TWSECrawler(download_dir=download_dir)


if __name__ == "__main__":
    # 直接執行時的簡單測試
    print("TWSE 爬蟲模組 - 測試模式")
    print("此模組設計為由主程式調用")
    print("如需測試，請執行主程式 (python ../main.py)")