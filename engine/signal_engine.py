"""
AutoTrader IDX — Signal Engine
Menggabungkan analisis teknikal + sentimen + makro menjadi sinyal final
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, List
from loguru import logger
from engine.technical import TechnicalSignal
from engine.sentiment import SentimentResult


@dataclass
class TradeSignal:
    ticker: str
    timestamp: datetime
    action: str              # STRONG_BUY / BUY / HOLD / SELL / STRONG_SELL
    confidence: float        # 0-100
    entry_price: float
    stop_loss: float
    take_profit: float
    risk_amount: float       # Rupiah
    reward_amount: float     # Rupiah
    lots_recommended: int
    timeframe: str           # scalping / swing
    tech_score: float
    sentiment_score: float
    overall_score: float
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


class SignalEngine:
    def __init__(self, config: dict):
        self.config = config
        self.weights = config.get("signal_weights", {
            "technical": 0.45,
            "sentiment": 0.30,
            "macro": 0.25
        })
        self.capital = config.get("capital", {}).get("total", 2000000)
        self.max_per_trade_pct = config.get("capital", {}).get("max_per_trade_pct", 0.10)
        self.sl_pct = config.get("capital", {}).get("stop_loss_pct", 0.03)
        self.rr_ratio = config.get("capital", {}).get("take_profit_rr", 2.0)
        self.thresholds = config.get("signal_thresholds", {
            "strong_buy": 75, "buy": 60, "hold_min": 40, "sell": 30, "strong_sell": 20
        })

    def generate_signal(
        self,
        ticker: str,
        tech: Optional[TechnicalSignal],
        sentiment: Optional[SentimentResult],
        current_price: float,
        trading_style: str = "swing"
    ) -> Optional[TradeSignal]:
        """Hasilkan sinyal trading final"""

        if tech is None:
            logger.warning(f"⚠️ {ticker}: No technical data")
            return None

        reasons = []
        warnings = []

        # === Hitung skor tiap layer ===
        tech_score = tech.score
        sent_score = sentiment.score if sentiment else 50.0

        # Macro score: gabungan kondisi umum
        macro_score = self._estimate_macro_score(sentiment)

        # === Overall score ===
        w = self.weights
        overall = (
            tech_score * w.get("technical", 0.45) +
            sent_score * w.get("sentiment", 0.30) +
            macro_score * w.get("macro", 0.25)
        )

        # === Generate reasons ===
        reasons.extend(self._build_reasons(tech, sentiment, tech_score, sent_score))
        warnings.extend(self._build_warnings(tech, sentiment))

        # === Tentukan action ===
        action = self._score_to_action(overall)

        # === Hitung entry/SL/TP ===
        if action in ["STRONG_BUY", "BUY"]:
            sl = current_price * (1 - self.sl_pct)
            risk_per = current_price - sl
            tp = current_price + (risk_per * self.rr_ratio)
            direction = "BUY"
        else:
            # Karena ini long-only (IDX), abaikan rekomendasi ENTRY jika SELL/HOLD
            # Portfolio Manager akan mengurus sinyal SELL untuk posisi terbuka
            logger.info(f"⚪ {ticker}: Diabaikan, score={overall:.1f} (Mencari sinyal BUY saja)")
            return None

        # === Position Sizing untuk modal 2 juta ===
        max_invest = self.capital * self.max_per_trade_pct
        lots = max(1, int(max_invest / (current_price * 100)))
        actual_invest = lots * current_price * 100
        risk_total = lots * 100 * abs(current_price - sl)
        reward_total = lots * 100 * abs(tp - current_price)

        # Validasi R:R
        if risk_total > 0 and reward_total / risk_total < 1.5:
            warnings.append("⚠️ Risk:Reward kurang optimal (<1.5)")

        # Validasi modal
        if actual_invest > self.capital * 0.15:
            warnings.append(f"⚠️ Investasi melebihi 15% modal (Rp {actual_invest:,.0f})")
            lots = max(1, int(self.capital * 0.10 / (current_price * 100)))

        logger.info(f"{'🟢' if 'BUY' in action else '🔴'} SIGNAL {ticker}: {action} "
                    f"@ {current_price:,.0f} | Score: {overall:.1f} | {lots} lot")

        return TradeSignal(
            ticker=ticker,
            timestamp=datetime.now(),
            action=action,
            confidence=round(overall, 1),
            entry_price=round(current_price),
            stop_loss=round(sl),
            take_profit=round(tp),
            risk_amount=round(risk_total),
            reward_amount=round(reward_total),
            lots_recommended=lots,
            timeframe=trading_style,
            tech_score=round(tech_score, 1),
            sentiment_score=round(sent_score, 1),
            overall_score=round(overall, 1),
            reasons=reasons,
            warnings=warnings
        )

    def _score_to_action(self, score: float) -> str:
        t = self.thresholds
        if score >= t.get("strong_buy", 75):  return "STRONG_BUY"
        if score >= t.get("buy", 60):         return "BUY"
        if score <= t.get("strong_sell", 20): return "STRONG_SELL"
        if score <= t.get("sell", 30):        return "SELL"
        return "HOLD"

    def _estimate_macro_score(self, sentiment: Optional[SentimentResult]) -> float:
        if sentiment is None:
            return 50.0
        geo_map = {"low": 60, "medium": 50, "high": 35, "critical": 20}
        return geo_map.get(sentiment.geopolitical_risk, 50)

    def _build_reasons(self, tech, sentiment, tech_score, sent_score) -> list:
        r = []
        if tech.rsi_signal == "oversold":
            r.append(f"📊 RSI={tech.rsi:.0f} — Oversold, potensi rebound")
        elif tech.rsi_signal == "overbought":
            r.append(f"📊 RSI={tech.rsi:.0f} — Overbought, waspadai reversal")
        if tech.macd_signal == "golden_cross":
            r.append("📈 MACD Golden Cross — Sinyal beli kuat")
        elif tech.macd_signal == "death_cross":
            r.append("📉 MACD Death Cross — Sinyal jual kuat")
        if tech.bb_signal in ["lower", "lower_extreme"]:
            r.append("🎯 Harga di lower Bollinger Band — Potensi beli")
        if tech.ema_trend == "strong_uptrend":
            r.append("🚀 EMA Ribbon: Strong Uptrend")
        elif tech.ema_trend == "strong_downtrend":
            r.append("⬇️ EMA Ribbon: Strong Downtrend")
        if tech.volume_signal == "surge":
            r.append(f"📢 Volume surge {tech.volume_ratio:.1f}x rata-rata — Konfirmasi kuat")
        if tech.pattern not in ["none", "normal"]:
            r.append(f"🕯️ Pattern: {tech.pattern}")
        if sentiment:
            if sent_score >= 65:
                r.append(f"📰 Sentimen positif ({sentiment.news_count} berita)")
            elif sent_score <= 35:
                r.append(f"📰 Sentimen negatif ({sentiment.news_count} berita)")
            if sentiment.geopolitical_risk in ["high", "critical"]:
                r.append(f"🌍 Risiko geopolitical: {sentiment.geopolitical_risk.upper()}")
        return r

    def _build_warnings(self, tech, sentiment) -> list:
        w = []
        if tech.volume_signal == "low":
            w.append("⚠️ Volume rendah — sinyal kurang reliable")
        if tech.ema_trend == "sideways":
            w.append("⚠️ Tren tidak jelas (sideways) — risiko choppy market")
        if sentiment and sentiment.geopolitical_risk in ["high", "critical"]:
            w.append(f"🚨 Risiko geopolitical {sentiment.geopolitical_risk.upper()} terdeteksi!")
        if 45 < tech.rsi < 55:
            w.append("⚠️ RSI di zona netral — konfirmasi indikator lain diperlukan")
        return w

    def scan_all(self, tickers: list, data_manager, tech_analyzer,
                 sentiment_result: SentimentResult, style: str = "swing") -> list:
        """Scan semua saham dalam watchlist"""
        signals = []
        logger.info(f"🔍 Scanning {len(tickers)} saham...")

        for ticker in tickers:
            try:
                # Ambil data
                period = "1y" if style == "swing" else "5d"
                interval = "1d" if style == "swing" else "5m"
                df = data_manager.get_stock_data(ticker, period=period, interval=interval)

                if df.empty or len(df) < 50:
                    continue

                # Analisis teknikal
                tech = tech_analyzer.analyze(df)
                price = float(df['close'].iloc[-1])

                # Generate signal
                signal = self.generate_signal(ticker, tech, sentiment_result, price, style)
                if signal:
                    signals.append(signal)

            except Exception as e:
                logger.error(f"❌ Error scanning {ticker}: {e}")

        # Sort by confidence
        signals.sort(key=lambda x: x.confidence, reverse=True)
        logger.info(f"✅ Scan selesai: {len(signals)} sinyal aktif dari {len(tickers)} saham")
        return signals
