"""
AutoTrader IDX — Data Manager
Mengambil dan mengelola data harga saham dari berbagai sumber gratis
"""
import yfinance as yf
import pandas as pd
import numpy as np
import requests
import json
import os
import time
from datetime import datetime, timedelta
from loguru import logger
from pathlib import Path


class DataManager:
    def __init__(self, config: dict):
        self.config = config
        self.cache_dir = Path(config["data"].get("cache_dir", "data/cache"))
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.cache = {}
        self.last_update = {}
        self.refresh_interval = config["data"].get("refresh_interval_seconds", 60)

    def get_stock_data(self, ticker: str, period: str = "1y", interval: str = "1d") -> pd.DataFrame:
        """Ambil data OHLCV dari Yahoo Finance"""
        cache_key = f"{ticker}_{period}_{interval}"

        # Cek apakah data masih fresh
        if cache_key in self.last_update:
            elapsed = (datetime.now() - self.last_update[cache_key]).seconds
            if elapsed < self.refresh_interval and cache_key in self.cache:
                return self.cache[cache_key]

        try:
            logger.info(f"📥 Fetching data: {ticker} ({interval}, {period})")
            stock = yf.Ticker(ticker)
            df = stock.history(period=period, interval=interval)

            if df.empty:
                logger.warning(f"⚠️ No data for {ticker}")
                return pd.DataFrame()

            # Bersihkan kolom
            df.index = pd.to_datetime(df.index)
            df = df[['Open', 'High', 'Low', 'Close', 'Volume']].copy()
            df.columns = ['open', 'high', 'low', 'close', 'volume']
            df.dropna(inplace=True)

            # Simpan ke cache
            self.cache[cache_key] = df
            self.last_update[cache_key] = datetime.now()

            # Simpan ke file cache
            cache_file = self.cache_dir / f"{cache_key.replace('/', '_')}.csv"
            df.to_csv(cache_file)

            return df

        except Exception as e:
            logger.error(f"❌ Error fetching {ticker}: {e}")
            # Coba load dari file cache
            return self._load_from_file_cache(cache_key)

    def get_intraday_data(self, ticker: str, interval: str = "5m") -> pd.DataFrame:
        """Data intraday untuk scalping"""
        return self.get_stock_data(ticker, period="5d", interval=interval)

    def get_stock_info(self, ticker: str) -> dict:
        """Info fundamental saham"""
        try:
            stock = yf.Ticker(ticker)
            info = stock.info
            return {
                "name": info.get("longName", ticker),
                "sector": info.get("sector", "Unknown"),
                "market_cap": info.get("marketCap", 0),
                "per": info.get("trailingPE", 0),
                "pbv": info.get("priceToBook", 0),
                "eps": info.get("trailingEps", 0),
                "roe": info.get("returnOnEquity", 0),
                "dividend_yield": info.get("dividendYield", 0),
                "52w_high": info.get("fiftyTwoWeekHigh", 0),
                "52w_low": info.get("fiftyTwoWeekLow", 0),
                "current_price": info.get("currentPrice", info.get("regularMarketPrice", 0)),
                "currency": info.get("currency", "IDR"),
            }
        except Exception as e:
            logger.error(f"❌ Error getting info for {ticker}: {e}")
            return {}

    def get_current_price(self, ticker: str) -> float:
        """Ambil harga terkini"""
        try:
            stock = yf.Ticker(ticker)
            data = stock.history(period="1d", interval="1m")
            if not data.empty:
                return float(data['Close'].iloc[-1])
            return 0.0
        except Exception as e:
            logger.error(f"❌ Error getting price for {ticker}: {e}")
            return 0.0

    def get_ihsg_data(self, period: str = "1mo") -> pd.DataFrame:
        """Data IHSG (^JKSE)"""
        return self.get_stock_data("^JKSE", period=period)

    def get_multiple_stocks(self, tickers: list, period: str = "1y") -> dict:
        """Ambil data multiple saham sekaligus"""
        result = {}
        for ticker in tickers:
            df = self.get_stock_data(ticker, period=period)
            if not df.empty:
                result[ticker] = df
            time.sleep(0.5)  # Rate limiting
        return result

    def get_usd_idr_rate(self) -> float:
        """Kurs USD/IDR terkini"""
        try:
            data = self.get_stock_data("USDIDR=X", period="5d", interval="1h")
            if not data.empty:
                return float(data['close'].iloc[-1])
            return 16000.0  # Default fallback
        except:
            return 16000.0

    def get_commodity_prices(self) -> dict:
        """Harga komoditas penting (CPO, Nikel, Batubara)"""
        commodities = {
            "gold": "GC=F",
            "oil": "CL=F",
            "nickel": "NI=F",
            "coal": "MTF=F",
        }
        prices = {}
        for name, ticker in commodities.items():
            try:
                data = self.get_stock_data(ticker, period="5d", interval="1d")
                if not data.empty:
                    prices[name] = float(data['close'].iloc[-1])
            except:
                prices[name] = 0.0
        return prices

    def get_global_indices(self) -> dict:
        """Indeks global: DJI, S&P500, Hang Seng, Nikkei"""
        indices = {
            "dji": "^DJI",
            "sp500": "^GSPC",
            "hang_seng": "^HSI",
            "nikkei": "^N225",
            "sti": "^STI",  # Singapore
        }
        result = {}
        for name, ticker in indices.items():
            try:
                data = self.get_stock_data(ticker, period="5d", interval="1d")
                if not data.empty:
                    last = data['close'].iloc[-1]
                    prev = data['close'].iloc[-2] if len(data) > 1 else last
                    result[name] = {
                        "price": float(last),
                        "change_pct": float((last - prev) / prev * 100) if prev > 0 else 0.0
                    }
            except:
                result[name] = {"price": 0.0, "change_pct": 0.0}
        return result

    def _load_from_file_cache(self, cache_key: str) -> pd.DataFrame:
        """Load data dari file cache jika API gagal"""
        cache_file = self.cache_dir / f"{cache_key.replace('/', '_')}.csv"
        if cache_file.exists():
            try:
                df = pd.read_csv(cache_file, index_col=0, parse_dates=True)
                logger.warning(f"📂 Loaded from file cache: {cache_key}")
                return df
            except:
                pass
        return pd.DataFrame()

    def filter_affordable_stocks(self, tickers: list, max_price: float, capital: float) -> list:
        """Filter saham yang terjangkau dengan modal 2 juta"""
        affordable = []
        for ticker in tickers:
            price = self.get_current_price(ticker)
            if price > 0 and price <= max_price:
                # Cek bisa beli minimal 5 lot (500 lembar)
                min_investment = price * 500
                if min_investment <= capital * 0.15:  # Max 15% per trade
                    affordable.append({
                        "ticker": ticker,
                        "price": price,
                        "max_lots": int((capital * 0.10) / (price * 100))
                    })
        return affordable
