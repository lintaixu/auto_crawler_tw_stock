"""
台灣股市爬蟲 Web UI
功能：
1. 網頁介面設定每日排程時間（存於 scheduler_config.json，重啟後保留）
2. 排程觸發或手動執行後，即時顯示爬取進度（進度條、成功/失敗數、目前股票）
3. 每日執行紀錄查詢：哪些股票沒有抓取到（失敗清單）

啟動方式：
    ./run.sh --ui          或
    venv/bin/python web_ui.py [port]

預設埠號 5000，瀏覽器開啟 http://<主機IP>:5000
"""

import os
import re
import sys
import json
import glob
import time
import threading
from datetime import datetime, timedelta

import pandas as pd
from flask import Flask, jsonify, request, render_template

from main import StockCrawlerOrchestrator, LOG_DIR, BASE_DIR, OUTPUT_DIR

CONFIG_FILE = os.path.join(BASE_DIR, "scheduler_config.json")
DEFAULT_CONFIG = {
    "enabled": True,
    "time": "22:00",       # 每日執行時間 HH:MM
    "markets": ["twse", "tpex"],
    "limit": None,          # None = 全部
    "weekdays_only": True,  # 只在週一至週五執行（股市假日不開盤）
}

app = Flask(__name__)

orchestrator = StockCrawlerOrchestrator()

# 執行狀態（跨執行緒共享）
_state_lock = threading.Lock()
_state = {
    "worker": None,          # 目前執行中的爬蟲執行緒
    "last_run_key": None,    # 排程最後觸發鍵 "YYYYMMDD HH:MM"，避免同一時間點重複觸發
    "last_trigger": None,    # 'schedule' | 'manual'
    "run_started_at": None,
    "run_markets": [],
}


# ---------------------------------------------------------------------------
# 設定檔
# ---------------------------------------------------------------------------

def load_config():
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        merged = dict(DEFAULT_CONFIG)
        merged.update({k: v for k, v in cfg.items() if k in DEFAULT_CONFIG})
        return merged
    except Exception:
        return dict(DEFAULT_CONFIG)


def save_config(cfg):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# 爬蟲執行
# ---------------------------------------------------------------------------

def _crawl_worker(markets, limit, trigger):
    """背景執行爬蟲，結束後寫入當日 JSON 摘要並重掃儲存狀態"""
    start_date = datetime.now().strftime("%Y%m%d")
    try:
        orchestrator.run_daily_task(markets=markets, limit=limit)
    finally:
        _write_daily_summary(trigger)
        # 以磁碟實際狀況為準，重新掃描本次執行涵蓋的日期（跨夜時起訖都掃）
        end_date = datetime.now().strftime("%Y%m%d")
        _scan_dates_async_force(sorted({start_date, end_date}))


def start_crawl(markets, limit, trigger):
    """啟動爬蟲執行緒；回傳 (成功與否, 訊息)"""
    with _state_lock:
        if orchestrator.is_running:
            return False, "爬蟲正在執行中"
        t = threading.Thread(
            target=_crawl_worker, args=(markets, limit, trigger), daemon=True
        )
        _state["worker"] = t
        _state["last_trigger"] = trigger
        _state["run_started_at"] = datetime.now().isoformat()
        _state["run_markets"] = markets
        t.start()
    return True, "已開始執行"


def _write_daily_summary(trigger):
    """每次執行完寫入 logs/summary_YYYYMMDD.json（同日多次執行會累加為列表）"""
    today = datetime.now().strftime("%Y%m%d")
    summary_file = os.path.join(LOG_DIR, f"summary_{today}.json")

    run_record = {
        "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "trigger": trigger,
        "stopped_early": orchestrator.monitor.stop_requested,
        "markets": [],
    }
    for s in orchestrator.monitor.get_summary():
        run_record["markets"].append({
            "market": s["market"],
            "success": s["success"],
            "failed": s["failed"],
            "total": s["total"],
            "duration": s["duration"],
            "failed_stocks": s["failed_stocks"],
        })

    runs = []
    if os.path.exists(summary_file):
        try:
            with open(summary_file, "r", encoding="utf-8") as f:
                runs = json.load(f)
        except Exception:
            runs = []
    runs.append(run_record)
    with open(summary_file, "w", encoding="utf-8") as f:
        json.dump(runs, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# 排程執行緒：每 20 秒檢查一次是否到達設定時間
# ---------------------------------------------------------------------------

def scheduler_loop():
    while True:
        try:
            cfg = load_config()
            now = datetime.now()
            is_weekend = now.weekday() >= 5
            if (cfg["enabled"] and not orchestrator.is_running
                    and not (cfg.get("weekdays_only") and is_weekend)):
                run_key = f"{now.strftime('%Y%m%d')} {cfg['time']}"
                if now.strftime("%H:%M") == cfg["time"] and _state["last_run_key"] != run_key:
                    _state["last_run_key"] = run_key
                    orchestrator.logger.info(f"[排程] 到達設定時間 {cfg['time']}，開始執行爬蟲")
                    start_crawl(cfg["markets"], cfg["limit"], trigger="schedule")
        except Exception as e:
            orchestrator.logger.error(f"[排程] 檢查失敗: {e}")
        threading.Event().wait(20)


def next_run_time(cfg):
    """計算下次排程執行時間"""
    if not cfg["enabled"]:
        return None
    try:
        hh, mm = map(int, cfg["time"].split(":"))
    except Exception:
        return None
    now = datetime.now()
    candidate = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    run_key = f"{now.strftime('%Y%m%d')} {cfg['time']}"
    if candidate <= now or _state["last_run_key"] == run_key:
        candidate += timedelta(days=1)
    if cfg.get("weekdays_only"):
        while candidate.weekday() >= 5:  # 5=週六, 6=週日
            candidate += timedelta(days=1)
    return candidate.strftime("%Y-%m-%d %H:%M")


# ---------------------------------------------------------------------------
# 歷史紀錄：優先讀 summary JSON，舊資料退回解析 report_*.txt
# ---------------------------------------------------------------------------

_REPORT_RE = re.compile(
    r"市場: (?P<market>TWSE|TPEX)\s*\n"
    r"\s*成功: (?P<success>\d+) 檔\s*\n"
    r"\s*失敗: (?P<failed>\d+) 檔\s*\n"
    r"\s*總計: (?P<total>\d+) 檔\s*\n"
    r"\s*耗時: (?P<duration>[\d:]+)\s*\n"
    r"(?:\s*失敗股票: (?P<failed_stocks>[^\n]+)\n)?"
)


def _parse_report_file(path):
    """解析舊格式 report_YYYYMMDD_HHMMSS.txt"""
    try:
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
    except Exception:
        return None

    m = re.search(r"report_(\d{8})_(\d{6})", os.path.basename(path))
    if not m:
        return None
    date_str, time_str = m.group(1), m.group(2)

    markets = []
    for match in _REPORT_RE.finditer(content):
        failed_raw = match.group("failed_stocks") or ""
        markets.append({
            "market": match.group("market"),
            "success": int(match.group("success")),
            "failed": int(match.group("failed")),
            "total": int(match.group("total")),
            "duration": match.group("duration"),
            "failed_stocks": [s.strip() for s in failed_raw.split(",") if s.strip()],
        })
    if not markets:
        return None
    return {
        "finished_at": f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:]} "
                       f"{time_str[:2]}:{time_str[2:4]}:{time_str[4:]}",
        "trigger": "unknown",
        "markets": markets,
    }


def get_history(days=30):
    """回傳近 N 天的執行紀錄，依日期分組（新→舊）"""
    by_date = {}

    # 1. summary JSON（新格式）
    for path in glob.glob(os.path.join(LOG_DIR, "summary_*.json")):
        m = re.search(r"summary_(\d{8})\.json", os.path.basename(path))
        if not m:
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                by_date.setdefault(m.group(1), []).extend(json.load(f))
        except Exception:
            continue

    # 2. 舊格式 report txt（若與同日 summary 的完成時間相近則視為同一次執行，跳過避免重複）
    def _is_same_run(a, b, seconds=300):
        try:
            ta = datetime.strptime(a, "%Y-%m-%d %H:%M:%S")
            tb = datetime.strptime(b, "%Y-%m-%d %H:%M:%S")
            return abs((ta - tb).total_seconds()) <= seconds
        except Exception:
            return False

    for path in glob.glob(os.path.join(LOG_DIR, "report_*.txt")):
        m = re.search(r"report_(\d{8})_", os.path.basename(path))
        if not m:
            continue
        record = _parse_report_file(path)
        if not record:
            continue
        existing = by_date.get(m.group(1), [])
        if any(_is_same_run(record["finished_at"], r.get("finished_at", "")) for r in existing):
            continue
        by_date.setdefault(m.group(1), []).append(record)

    merged = by_date

    result = []
    for date in sorted(merged.keys(), reverse=True)[:days]:
        runs = sorted(merged[date], key=lambda r: r.get("finished_at", ""), reverse=True)
        total_failed = sum(
            mk["failed"] for r in runs for mk in r.get("markets", [])
        )
        result.append({
            "date": f"{date[:4]}-{date[4:6]}-{date[6:]}",
            "runs": runs,
            "total_failed": total_failed,
        })
    return result


# ---------------------------------------------------------------------------
# 儲存狀態掃描：以 NAS 上實際存在的檔案為準，判斷每日哪些股票缺資料
# （執行結果報告只反映當次爬取；補抓後應以磁碟上的檔案為依據）
# ---------------------------------------------------------------------------

COVERAGE_DIR = os.path.join(LOG_DIR, "coverage")
os.makedirs(COVERAGE_DIR, exist_ok=True)

_coverage_lock = threading.Lock()
_coverage_scanning = set()   # 掃描中的日期


def _expected_codes(date):
    """讀取當日股票清單（爬蟲每次執行都會存），回傳 {market: [codes]}。
    沒有清單檔的日期視為「非交易日或未執行」。"""
    result = {}
    for market in ("twse", "tpex"):
        path = os.path.join(OUTPUT_DIR, f"stock_list_{market}_{date}.csv")
        if os.path.exists(path):
            try:
                df = pd.read_csv(path, dtype=str, encoding="utf-8-sig")
                codes = df["股票代碼"].dropna().str.strip().tolist()
                if codes:
                    result[market.upper()] = codes
            except Exception as e:
                orchestrator.logger.warning(f"[覆蓋率] 讀取股票清單失敗 {path}: {e}")
    return result


def _cache_path(date):
    return os.path.join(COVERAGE_DIR, f"coverage_{date}.json")


def scan_coverage(date, force=False):
    """掃描指定日期（YYYYMMDD）NAS 實際儲存狀況。
    結果快取於 logs/coverage/；當日資料 10 分鐘後自動重掃，過去日期用快取。"""
    today = datetime.now().strftime("%Y%m%d")
    cache_file = _cache_path(date)

    # 當日快取有效時間：爬取中 60 秒（讓網頁即時反映儲存進度），閒置時 10 分鐘
    today_ttl = 60 if orchestrator.is_running else 600

    if not force and os.path.exists(cache_file):
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                cached = json.load(f)
            if date < today or time.time() - cached.get("scanned_at", 0) < today_ttl:
                return cached
        except Exception:
            pass

    expected = _expected_codes(date)
    if not expected:
        result = {"date": date, "no_data": True, "scanned_at": time.time(), "markets": {}}
    else:
        markets = {}
        for market, codes in expected.items():
            missing = []
            for code in codes:
                stock_dir = os.path.join(OUTPUT_DIR, code, date)
                try:
                    has_csv = any(f.endswith(".csv") for f in os.listdir(stock_dir))
                except OSError:
                    has_csv = False
                if not has_csv:
                    missing.append(code)
            markets[market] = {
                "expected": len(codes),
                "saved": len(codes) - len(missing),
                "missing": missing,
            }
        result = {"date": date, "no_data": False, "scanned_at": time.time(), "markets": markets}

    try:
        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False)
    except Exception:
        pass
    return result


def _scan_dates_async(dates):
    """背景逐日掃描（避免第一次載入時卡住 API）"""
    def worker():
        for d in dates:
            try:
                scan_coverage(d)
            except Exception as e:
                orchestrator.logger.warning(f"[覆蓋率] 掃描 {d} 失敗: {e}")
            finally:
                with _coverage_lock:
                    _coverage_scanning.discard(d)
    threading.Thread(target=worker, daemon=True).start()


def _scan_dates_async_force(dates):
    """背景強制重掃（爬取結束後呼叫，讓紀錄立即反映最新儲存狀況）"""
    def worker():
        for d in dates:
            try:
                scan_coverage(d, force=True)
            except Exception as e:
                orchestrator.logger.warning(f"[覆蓋率] 重掃 {d} 失敗: {e}")
    threading.Thread(target=worker, daemon=True).start()


def get_coverage(days=30):
    """回傳近 N 天儲存狀態。沒有快取的日期回 pending 並觸發背景掃描。"""
    today = datetime.now()
    results, to_scan = [], []

    for i in range(days):
        day = today - timedelta(days=i)
        if day.weekday() >= 5:   # 週六日股市休市，不列入儲存狀態
            continue
        date = day.strftime("%Y%m%d")
        cache_file = _cache_path(date)
        is_today = date == today.strftime("%Y%m%d")

        cached = None
        if os.path.exists(cache_file):
            try:
                with open(cache_file, "r", encoding="utf-8") as f:
                    cached = json.load(f)
            except Exception:
                cached = None

        today_ttl = 60 if orchestrator.is_running else 600
        fresh = cached and (not is_today or time.time() - cached.get("scanned_at", 0) < today_ttl)
        if fresh:
            entry = dict(cached)
            if is_today and orchestrator.is_running:
                entry["in_progress"] = True
            results.append(entry)
            continue

        with _coverage_lock:
            scanning = date in _coverage_scanning
            if not scanning:
                _coverage_scanning.add(date)
                to_scan.append(date)
        # 掃描期間先回舊快取（若有），否則回 pending
        entry = dict(cached) if cached else {"date": date, "pending": True, "markets": {}}
        if is_today and orchestrator.is_running:
            entry["in_progress"] = True
        results.append(entry)

    if to_scan:
        _scan_dates_async(to_scan)

    return results


# ---------------------------------------------------------------------------
# API 路由
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/status")
def api_status():
    stats = {}
    for market in ("twse", "tpex"):
        s = orchestrator.monitor.stats[market]
        done = s["success"] + s["failed"]
        stats[market] = {
            "success": s["success"],
            "failed": s["failed"],
            "total": s["total"],
            "done": done,
            "percent": round(done / s["total"] * 100, 1) if s["total"] else 0,
            "current": s["current"],
            "start_time": s["start_time"].strftime("%H:%M:%S") if s["start_time"] else None,
            "end_time": s["end_time"].strftime("%H:%M:%S") if s["end_time"] else None,
            "active": bool(s["start_time"] and not s["end_time"]) and orchestrator.is_running,
            "failed_stocks": list(orchestrator.monitor.failed_stocks[market]),
        }

    cfg = load_config()
    now = datetime.now()
    return jsonify({
        "is_weekend": now.weekday() >= 5,
        "weekday_name": "一二三四五六日"[now.weekday()],
        "running": orchestrator.is_running,
        "stop_requested": orchestrator.monitor.stop_requested,
        "trigger": _state["last_trigger"],
        "run_started_at": _state["run_started_at"],
        "run_markets": _state["run_markets"],
        "stats": stats,
        "config": cfg,
        "next_run": next_run_time(cfg),
        "server_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })


@app.route("/api/config", methods=["GET", "POST"])
def api_config():
    if request.method == "GET":
        return jsonify(load_config())

    data = request.get_json(force=True) or {}
    cfg = load_config()

    if "time" in data:
        if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", str(data["time"])):
            return jsonify({"ok": False, "error": "時間格式錯誤，請使用 HH:MM"}), 400
        cfg["time"] = data["time"]

    if "enabled" in data:
        cfg["enabled"] = bool(data["enabled"])

    if "weekdays_only" in data:
        cfg["weekdays_only"] = bool(data["weekdays_only"])

    if "markets" in data:
        markets = [m for m in data["markets"] if m in ("twse", "tpex")]
        if not markets:
            return jsonify({"ok": False, "error": "至少選擇一個市場"}), 400
        cfg["markets"] = markets

    if "limit" in data:
        limit = data["limit"]
        if limit in (None, "", 0, "0"):
            cfg["limit"] = None
        else:
            try:
                cfg["limit"] = max(1, int(limit))
            except (TypeError, ValueError):
                return jsonify({"ok": False, "error": "數量限制必須是整數"}), 400

    save_config(cfg)
    orchestrator.logger.info(
        f"[UI] 排程設定已更新: 時間={cfg['time']} 啟用={cfg['enabled']} "
        f"僅平日={cfg.get('weekdays_only')} 市場={cfg['markets']} 限制={cfg['limit']}"
    )
    return jsonify({"ok": True, "config": cfg, "next_run": next_run_time(cfg)})


@app.route("/api/run", methods=["POST"])
def api_run():
    data = request.get_json(silent=True) or {}
    cfg = load_config()
    markets = data.get("markets") or cfg["markets"]
    limit = data.get("limit", cfg["limit"])
    ok, msg = start_crawl(markets, limit, trigger="manual")
    return jsonify({"ok": ok, "message": msg}), (200 if ok else 409)


@app.route("/api/stop", methods=["POST"])
def api_stop():
    if not orchestrator.is_running:
        return jsonify({"ok": False, "message": "目前沒有執行中的任務"}), 409
    orchestrator.monitor.stop_requested = True
    orchestrator.logger.warning("[UI] 使用者要求停止爬蟲，將於目前股票完成後中斷")
    return jsonify({"ok": True, "message": "已送出停止指令，將於目前股票完成後中斷"})


@app.route("/api/history")
def api_history():
    days = request.args.get("days", 30, type=int)
    return jsonify(get_history(days=days))


@app.route("/api/coverage")
def api_coverage():
    days = request.args.get("days", 30, type=int)
    return jsonify(get_coverage(days=min(days, 60)))


@app.route("/api/coverage/<date>")
def api_coverage_date(date):
    if not re.match(r"^\d{8}$", date):
        return jsonify({"error": "日期格式錯誤，請使用 YYYYMMDD"}), 400
    force = request.args.get("refresh", 0, type=int) == 1
    return jsonify(scan_coverage(date, force=force))


@app.route("/api/log/today")
def api_log_today():
    """回傳今日日誌檔最後 N 行"""
    lines_n = request.args.get("lines", 50, type=int)
    log_file = os.path.join(LOG_DIR, f"crawler_{datetime.now().strftime('%Y%m%d')}.log")
    if not os.path.exists(log_file):
        return jsonify({"lines": [], "file": None})
    with open(log_file, "r", encoding="utf-8") as f:
        lines = f.readlines()
    return jsonify({"lines": [l.rstrip() for l in lines[-lines_n:]], "file": log_file})


def main():
    port = 5000
    if len(sys.argv) > 1 and sys.argv[1].isdigit():
        port = int(sys.argv[1])

    threading.Thread(target=scheduler_loop, daemon=True).start()
    orchestrator.logger.info(f"[UI] Web 介面已啟動: http://0.0.0.0:{port}")
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
