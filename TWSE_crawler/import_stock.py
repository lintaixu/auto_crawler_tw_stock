import os
import json
import pandas as pd
from sqlalchemy import create_engine

# 1. 建立連線：從專案根目錄的 db_config.json 讀取（範本見 db_config.example.json）
_cfg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "db_config.json")
with open(_cfg_path, "r", encoding="utf-8") as _f:
    _cfg = json.load(_f)
engine = create_engine(
    f"postgresql://{_cfg['user']}:{_cfg['password']}@{_cfg['host']}:{_cfg['port']}/{_cfg['database']}"
)

# 2. 讀取你的特徵資料檔案
file_path = 'mapping_result_final_classified_selected.csv'
print(f"正在讀取檔案: {file_path}")
df = pd.read_csv(file_path)

# 3. 處理日期格式 (確保能對應你之前建表的 DATE 型態)
df['date'] = pd.to_datetime(df['date'])

# 4. 正式寫入資料庫
# if_exists='append' 會將資料填入你剛才建好的 stock_features_master 表中
print("正在將資料灌入 Ubuntu NAS...")
df.to_sql('stock_features_master', engine, if_exists='append', index=False, chunksize=1000)

print("匯入完成！148 欄特徵已安全存入 RAID 5 儲存中心。")