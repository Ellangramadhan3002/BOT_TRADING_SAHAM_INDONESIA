"""
AutoTrader IDX — Technical Analysis Engine
Menghitung semua indikator teknikal menggunakan pandas-ta
"""
import pandas as pd
import numpy as np
import ta as ta_lib
from ta.momentum import RSIIndicator, StochasticOscillator
from ta.trend import MACD, EMAIndicator
from ta.volatility import BollingerBands
from ta.volume import OnBalanceVolumeIndicator
from loguru import logger
from dataclasses import dataclass
from typing import Optional


@dataclass
class TechnicalSignal:
    rsi: float
    rsi_signal: str
    macd_signal: str
    macd_hist: float
    bb_signal: str
    bb_position: float
    ema_trend: str
    ema9: float
    ema20: float
    ema50: float
    volume_ratio: float
    volume_signal: str
    pattern: str
    support: float
    resistance: float
    score: float
    action: str


class TechnicalAnalyzer:
    def __init__(self, config: dict):
        ind = config.get("indicators", {})
        self.rsi_period    = ind.get("rsi", {}).get("period", 14)
        self.rsi_oversold  = ind.get("rsi", {}).get("oversold", 30)
        self.rsi_overbought= ind.get("rsi", {}).get("overbought", 70)
        self.bb_period     = ind.get("bollinger", {}).get("period", 20)
        self.bb_std        = ind.get("bollinger", {}).get("std_dev", 2.0)
        self.ema_short     = ind.get("ema", {}).get("short", 9)
        self.ema_medium    = ind.get("ema", {}).get("medium", 20)
        self.ema_long      = ind.get("ema", {}).get("long", 50)
        self.vol_period    = ind.get("volume", {}).get("ma_period", 20)
        self.vol_surge     = ind.get("volume", {}).get("surge_multiplier", 2.0)

    def analyze(self, df: pd.DataFrame) -> Optional[TechnicalSignal]:
        if df is None or len(df) < 50:
            return None
        try:
            df = df.copy()
            # RSI
            rsi_ind = RSIIndicator(df['close'], window=self.rsi_period)
            df['rsi'] = rsi_ind.rsi()
            rsi_val = float(df['rsi'].iloc[-1]) if not pd.isna(df['rsi'].iloc[-1]) else 50
            rsi_signal = self._classify_rsi(rsi_val)

            # MACD
            macd_ind = MACD(df['close'], window_fast=12, window_slow=26, window_sign=9)
            df['macd_hist'] = macd_ind.macd_diff()
            macd_hist_val = float(df['macd_hist'].iloc[-1]) if not pd.isna(df['macd_hist'].iloc[-1]) else 0.0
            prev_hist = float(df['macd_hist'].iloc[-2]) if len(df)>1 and not pd.isna(df['macd_hist'].iloc[-2]) else 0.0
            macd_signal = self._classify_macd(macd_hist_val, prev_hist)

            # Bollinger Bands
            bb_ind = BollingerBands(df['close'], window=self.bb_period, window_dev=self.bb_std)
            bb_pos, bb_signal = 0.5, "middle"
            bb_lower = float(bb_ind.bollinger_lband().iloc[-1])
            bb_upper = float(bb_ind.bollinger_hband().iloc[-1])
            cur = float(df['close'].iloc[-1])
            if (bb_upper - bb_lower) > 0:
                bb_pos = (cur - bb_lower) / (bb_upper - bb_lower)
            bb_signal = self._classify_bb(bb_pos)

            # EMA
            ema9  = float(EMAIndicator(df['close'], window=self.ema_short).ema_indicator().iloc[-1])
            ema20 = float(EMAIndicator(df['close'], window=self.ema_medium).ema_indicator().iloc[-1])
            ema50 = float(EMAIndicator(df['close'], window=self.ema_long).ema_indicator().iloc[-1])
            price = float(df['close'].iloc[-1])
            ema_trend = self._classify_ema_trend(ema9, ema20, ema50, price)

            # Volume
            df['vol_ma'] = df['volume'].rolling(window=self.vol_period).mean()
            vol_cur = float(df['volume'].iloc[-1])
            vol_ma  = float(df['vol_ma'].iloc[-1]) if not pd.isna(df['vol_ma'].iloc[-1]) else 1
            vol_ratio = vol_cur / vol_ma if vol_ma > 0 else 1.0
            vol_signal = "surge" if vol_ratio >= self.vol_surge else ("low" if vol_ratio < 0.5 else "normal")

            # Support & Resistance
            support, resistance = self._find_sr(df)
            pattern = self._detect_pattern(df)
            score = self._calc_score(rsi_val, rsi_signal, macd_signal, macd_hist_val,
                                     bb_pos, bb_signal, ema_trend, vol_ratio, vol_signal, pattern)
            action = "BUY" if score >= 65 else ("SELL" if score <= 35 else "HOLD")

            return TechnicalSignal(
                rsi=round(rsi_val,2), rsi_signal=rsi_signal,
                macd_signal=macd_signal, macd_hist=round(macd_hist_val,4),
                bb_signal=bb_signal, bb_position=round(bb_pos,3),
                ema_trend=ema_trend, ema9=round(ema9,2), ema20=round(ema20,2), ema50=round(ema50,2),
                volume_ratio=round(vol_ratio,2), volume_signal=vol_signal,
                pattern=pattern, support=round(support,2), resistance=round(resistance,2),
                score=round(score,1), action=action
            )
        except Exception as e:
            logger.error(f"Technical analysis error: {e}")
            return None

    def _classify_rsi(self, v):
        if v < self.rsi_oversold: return "oversold"
        if v > self.rsi_overbought: return "overbought"
        if v < 45: return "weakening"
        if v > 55: return "strengthening"
        return "neutral"

    def _classify_macd(self, hist, prev):
        if hist > 0 and prev <= 0: return "golden_cross"
        if hist < 0 and prev >= 0: return "death_cross"
        if hist > 0 and hist > prev: return "bullish"
        if hist < 0 and hist < prev: return "bearish"
        return "neutral"

    def _classify_bb(self, pos):
        if pos <= 0.05: return "lower_extreme"
        if pos <= 0.20: return "lower"
        if pos >= 0.95: return "upper_extreme"
        if pos >= 0.80: return "upper"
        return "middle"

    def _classify_ema_trend(self, e9, e20, e50, price):
        if e9 > e20 > e50 and price > e9: return "strong_uptrend"
        if e9 > e20 > e50: return "uptrend"
        if e9 < e20 < e50 and price < e9: return "strong_downtrend"
        if e9 < e20 < e50: return "downtrend"
        return "sideways"

    def _find_sr(self, df):
        try:
            r = df.tail(50)
            return r['low'].nsmallest(5).mean(), r['high'].nlargest(5).mean()
        except:
            p = float(df['close'].iloc[-1])
            return p*0.97, p*1.03

    def _detect_pattern(self, df):
        try:
            o, h, l, c = df['open'].iloc[-1], df['high'].iloc[-1], df['low'].iloc[-1], df['close'].iloc[-1]
            body = abs(c-o); rng = h-l
            if rng == 0: return "none"
            lo_wick = min(o,c)-l; up_wick = h-max(o,c)
            if body/rng < 0.10: return "doji"
            if lo_wick > body*2 and c > o: return "hammer"
            if up_wick > body*2 and c < o: return "shooting_star"
            if len(df) >= 2:
                po, pc = df['open'].iloc[-2], df['close'].iloc[-2]
                if pc < po and c > o and o < pc and c > po: return "bullish_engulfing"
                if pc > po and c < o and o > pc and c < po: return "bearish_engulfing"
            if body/rng > 0.90: return "marubozu_bullish" if c > o else "marubozu_bearish"
            return "normal"
        except:
            return "none"

    def _calc_score(self, rsi, rsi_sig, macd_sig, macd_hist,
                    bb_pos, bb_sig, ema_trend, vol_ratio, vol_sig, pattern):
        s = 50.0
        rsi_map = {"oversold":20,"weakening":10,"neutral":0,"strengthening":-5,"overbought":-20}
        macd_map = {"golden_cross":20,"bullish":10,"neutral":0,"bearish":-10,"death_cross":-20}
        bb_map = {"lower_extreme":15,"lower":8,"middle":0,"upper":-8,"upper_extreme":-15}
        ema_map = {"strong_uptrend":15,"uptrend":8,"sideways":0,"downtrend":-8,"strong_downtrend":-15}
        s += rsi_map.get(rsi_sig, 0)
        s += macd_map.get(macd_sig, 0)
        s += bb_map.get(bb_sig, 0)
        s += ema_map.get(ema_trend, 0)
        dir_mult = 1 if s > 50 else -1
        if vol_ratio >= 2.0: s += 10*dir_mult
        elif vol_ratio >= 1.5: s += 5*dir_mult
        elif vol_sig == "low": s -= 5
        bull_pat = ["hammer","bullish_engulfing","marubozu_bullish"]
        bear_pat = ["shooting_star","bearish_engulfing","marubozu_bearish"]
        if pattern in bull_pat: s += 10
        elif pattern in bear_pat: s -= 10
        return max(0.0, min(100.0, s))

    def get_sl_tp(self, df, action, entry, sl_pct=0.03, rr=2.0):
        support, resistance = self._find_sr(df)
        if action == "BUY":
            sl = max(entry*(1-sl_pct), support*0.995)
            risk = entry - sl
            tp = entry + risk*rr
        else:
            sl = min(entry*(1+sl_pct), resistance*1.005)
            risk = sl - entry
            tp = entry - risk*rr
        return {"entry":round(entry), "stop_loss":round(sl), "take_profit":round(tp),
                "risk":round(abs(entry-sl)), "reward":round(abs(tp-entry)), "rr":rr}
