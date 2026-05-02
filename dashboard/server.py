"""
AutoTrader IDX — FastAPI Dashboard Server
Web server untuk monitoring real-time via browser
"""
import asyncio
import json
import os
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Optional
import yfinance as yf
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn
from loguru import logger

app = FastAPI(title="AutoTrader IDX", version="1.0.0")

app.add_middleware(CORSMiddleware, allow_origins=["*"],
                   allow_methods=["*"], allow_headers=["*"])

# Mount static files
static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

# Global state (shared with trading engine)
_state = {
    "mode": "paper",       # paper / live
    "auto_execute": False,
    "signals": [],
    "portfolio": {},
    "news": [],
    "chart_data": {},
    "watchlist": [],
    "last_scan": None,
    "ihsg": {"price": 0, "change_pct": 0},
    "sentiment": {"score": 50, "geo_risk": "low", "summary": "Memuat data..."},
    "global_indices": {},
    "alerts": []
}
_clients = set()

# ==================== WebSocket ====================

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    global _clients
    await websocket.accept()
    _clients.add(websocket)
    logger.info(f"🔌 Client connected. Total: {len(_clients)}")
    try:
        # Kirim state awal
        await websocket.send_json({"type": "init", "data": _state})
        while True:
            data = await websocket.receive_text()
            msg = json.loads(data)
            await handle_client_message(websocket, msg)
    except WebSocketDisconnect:
        _clients.discard(websocket)
        logger.info(f"🔌 Client disconnected. Total: {len(_clients)}")
    except Exception as e:
        _clients.discard(websocket)
        logger.error(f"WS error: {e}")

async def handle_client_message(ws: WebSocket, msg: dict):
    """Handle pesan dari dashboard"""
    action = msg.get("action")
    if action == "toggle_auto":
        _state["auto_execute"] = not _state["auto_execute"]
        await broadcast({"type": "mode_change", "auto_execute": _state["auto_execute"]})
    elif action == "set_mode":
        _state["mode"] = msg.get("mode", "paper")
        await broadcast({"type": "mode_change", "mode": _state["mode"]})
    elif action == "force_scan":
        await ws.send_json({"type": "info", "msg": "🔍 Scan dimulai..."})
    elif action == "manual_buy":
        ticker = msg.get("ticker")
        lots = msg.get("lots", 1)
        price = msg.get("price", 0)
        await ws.send_json({"type": "order_ack",
                            "msg": f"✅ Manual BUY {lots} lot {ticker} @ {price:,.0f}"})
    elif action == "manual_sell":
        ticker = msg.get("ticker")
        await ws.send_json({"type": "order_ack",
                            "msg": f"✅ Manual SELL {ticker}"})
    elif action == "add_watchlist":
        ticker = msg.get("ticker", "").upper()
        if ticker and ticker not in _state["watchlist"]:
            _state["watchlist"].append(ticker)
            await broadcast({"type": "watchlist_update", "watchlist": _state["watchlist"]})
    elif action == "remove_watchlist":
        ticker = msg.get("ticker", "").upper()
        if ticker in _state["watchlist"]:
            _state["watchlist"].remove(ticker)
            await broadcast({"type": "watchlist_update", "watchlist": _state["watchlist"]})

async def broadcast(data: dict):
    """Kirim update ke semua connected clients"""
    dead = set()
    for ws in _clients:
        try:
            await ws.send_json(data)
        except:
            dead.add(ws)
    _clients -= dead

async def push_update(update_type: str, data: dict):
    """Dipanggil dari trading engine untuk push update"""
    await broadcast({"type": update_type, "data": data, "timestamp": datetime.now().isoformat()})

# ==================== REST API ====================

@app.get("/")
async def dashboard():
    return FileResponse(str(static_dir / "index.html"))

@app.get("/api/state")
async def get_state():
    return JSONResponse(_state)

@app.get("/api/portfolio")
async def get_portfolio():
    return JSONResponse(_state.get("portfolio", {}))

@app.get("/api/signals")
async def get_signals():
    return JSONResponse(_state.get("signals", []))

@app.get("/api/chart/{ticker}")
async def get_chart_data(ticker: str, period: str = "1mo", interval: str = "1d"):
    data = _state.get("chart_data", {}).get(ticker, {})
    return JSONResponse(data)

@app.get("/api/news")
async def get_news():
    return JSONResponse(_state.get("news", []))

@app.get("/api/prices")
async def get_prices(tickers: str = ""):
    """Harga REAL-TIME dari Yahoo Finance untuk watchlist"""
    ticker_list = [t.strip() for t in tickers.split(",") if t.strip()]
    if not ticker_list:
        ticker_list = _state.get("watchlist", [])
    if not ticker_list:
        return JSONResponse([])
    result = []
    try:
        data = yf.download(ticker_list, period="2d", interval="1d",
                           auto_adjust=True, progress=False, threads=True)
        for ticker in ticker_list:
            try:
                if len(ticker_list) == 1:
                    close_series = data["Close"]
                else:
                    close_series = data["Close"][ticker]
                close_series = close_series.dropna()
                if len(close_series) < 1:
                    continue
                price = float(close_series.iloc[-1])
                prev  = float(close_series.iloc[-2]) if len(close_series) > 1 else price
                chg   = round((price - prev) / prev * 100, 2) if prev > 0 else 0
                result.append({"ticker": ticker, "price": round(price, 0),
                               "change_pct": chg, "prev_close": round(prev, 0)})
            except Exception:
                result.append({"ticker": ticker, "price": 0, "change_pct": 0, "prev_close": 0})
    except Exception as e:
        logger.error(f"Price fetch error: {e}")
    return JSONResponse(result)

@app.get("/api/price/{ticker}")
async def get_single_price(ticker: str):
    """Harga satu saham dari Yahoo Finance"""
    try:
        t = yf.Ticker(ticker)
        hist = t.history(period="2d", interval="1d")
        if hist.empty:
            return JSONResponse({"ticker": ticker, "price": 0, "change_pct": 0})
        price = float(hist["Close"].iloc[-1])
        prev  = float(hist["Close"].iloc[-2]) if len(hist) > 1 else price
        chg   = round((price - prev) / prev * 100, 2) if prev > 0 else 0
        return JSONResponse({"ticker": ticker, "price": round(price, 0),
                             "change_pct": chg, "prev_close": round(prev, 0)})
    except Exception as e:
        return JSONResponse({"ticker": ticker, "price": 0, "change_pct": 0, "error": str(e)})

@app.get("/api/chart_data/{ticker}")
async def get_chart_data_real(ticker: str, interval: str = "1d", period: str = "3mo"):
    """Data candlestick REAL dari Yahoo Finance untuk chart"""
    try:
        t = yf.Ticker(ticker)
        df = t.history(period=period, interval=interval)
        if df.empty:
            return JSONResponse({"candles": [], "ticker": ticker})
        df = df.reset_index()
        candles = []
        for _, row in df.iterrows():
            ts = row["Datetime"] if "Datetime" in df.columns else row["Date"]
            if hasattr(ts, "timestamp"):
                epoch = int(ts.timestamp())
            else:
                import time
                epoch = int(pd.Timestamp(ts).timestamp())
            candles.append({
                "time": epoch,
                "open":  round(float(row["Open"]), 0),
                "high":  round(float(row["High"]), 0),
                "low":   round(float(row["Low"]), 0),
                "close": round(float(row["Close"]), 0),
                "volume": int(row["Volume"])
            })
        return JSONResponse({"candles": candles, "ticker": ticker,
                             "interval": interval, "period": period})
    except Exception as e:
        logger.error(f"Chart data error {ticker}: {e}")
        return JSONResponse({"candles": [], "ticker": ticker, "error": str(e)})

@app.get("/api/all_stocks")
async def get_all_stocks():
    """Daftar semua saham BEI yang tersedia"""
    all_stocks_file = Path("data/all_stocks.json")
    if all_stocks_file.exists():
        with open(all_stocks_file, "r", encoding="utf-8") as f:
            return JSONResponse(json.load(f))
    # Fallback: kembalikan watchlist default dari config
    saham_idx_file = Path("data/saham_idx.json")
    if saham_idx_file.exists():
        with open(saham_idx_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        all_s = data.get("lq45", []) + data.get("saham_murah", []) + data.get("sektor_komoditas", [])
        return JSONResponse({"total": len(all_s), "stocks": all_s,
                             "note": "Jalankan python data/fetch_all_stocks.py untuk load semua saham BEI"})
    return JSONResponse({"total": 0, "stocks": []})

@app.get("/api/broker_status")
async def broker_status():
    """Status koneksi broker"""
    import yaml
    try:
        with open("config.yaml") as f:
            cfg = yaml.safe_load(f)
        broker = cfg.get("broker", {})
        has_creds = bool(broker.get("username") and broker.get("password"))
        return JSONResponse({
            "broker": broker.get("name", "ipot"),
            "mode": cfg.get("trading_mode", "paper"),
            "simulation": broker.get("simulation_mode", True),
            "connected": has_creds and not broker.get("simulation_mode", True),
            "has_credentials": has_creds,
            "data_source": "Yahoo Finance (delay ~15 menit)",
            "note": "Isi username/password/pin di config.yaml untuk live trading"
        })
    except Exception as e:
        return JSONResponse({"error": str(e)})

@app.post("/api/toggle_mode")
async def toggle_mode():
    _state["auto_execute"] = not _state["auto_execute"]
    await broadcast({"type": "mode_change", "auto_execute": _state["auto_execute"]})
    return {"auto_execute": _state["auto_execute"]}

@app.post("/api/manual_order")
async def manual_order(order: dict):
    return JSONResponse({"success": True, "msg": "Order diterima (paper mode)"})

@app.get("/api/health")
async def health():
    return {"status": "ok", "time": datetime.now().isoformat(),
            "clients": len(_clients), "mode": _state["mode"]}

# ==================== State Updater ====================

def update_state(key: str, value):
    """Dipanggil dari trading engine untuk update state"""
    _state[key] = value

def get_state_ref():
    return _state

def run_server(host="0.0.0.0", port=8080):
    """Jalankan web server"""
    logger.info(f"🌐 Dashboard: http://localhost:{port}")
    uvicorn.run(app, host=host, port=port, log_level="warning")
