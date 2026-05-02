"""
AutoTrader IDX — Telegram Notification Bot
Kirim alert sinyal trading via Telegram
"""
import asyncio
from datetime import datetime
from loguru import logger

try:
    from telegram import Bot
    from telegram.error import TelegramError
    TELEGRAM_AVAILABLE = True
except ImportError:
    TELEGRAM_AVAILABLE = False
    logger.warning("python-telegram-bot not installed. Telegram notifications disabled.")


class TelegramNotifier:
    def __init__(self, config: dict):
        tg = config.get("telegram", {})
        self.enabled = tg.get("enabled", False) and TELEGRAM_AVAILABLE
        self.token = tg.get("bot_token", "")
        self.chat_id = tg.get("chat_id", "")
        self.bot = None
        if self.enabled and self.token and self.chat_id:
            try:
                self.bot = Bot(token=self.token)
                logger.info("✅ Telegram bot initialized")
            except Exception as e:
                logger.error(f"❌ Telegram init error: {e}")
                self.enabled = False
        elif self.enabled:
            logger.warning("⚠️ Telegram enabled tapi token/chat_id kosong di config.yaml")
            self.enabled = False

    def send(self, message: str):
        """Kirim pesan ke Telegram"""
        if not self.enabled:
            logger.info(f"[TELEGRAM DISABLED] {message[:100]}")
            return
        try:
            loop = asyncio.new_event_loop()
            loop.run_until_complete(self._async_send(message))
            loop.close()
        except Exception as e:
            logger.error(f"❌ Telegram send error: {e}")

    async def _async_send(self, message: str):
        await self.bot.send_message(
            chat_id=self.chat_id,
            text=message,
            parse_mode="HTML"
        )

    def send_signal(self, signal):
        """Format dan kirim sinyal trading"""
        action_emoji = {
            "STRONG_BUY": "🟢🟢", "BUY": "🟢",
            "STRONG_SELL": "🔴🔴", "SELL": "🔴", "HOLD": "⚪"
        }
        emoji = action_emoji.get(signal.action, "⚪")
        msg = (
            f"{emoji} <b>SINYAL {signal.action}</b> — {signal.ticker}\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"💰 Entry   : <b>Rp {signal.entry_price:,.0f}</b>\n"
            f"🛑 Stop Loss : Rp {signal.stop_loss:,.0f}\n"
            f"🎯 Take Profit: Rp {signal.take_profit:,.0f}\n"
            f"📦 Lots    : {signal.lots_recommended} lot\n"
            f"📊 Confidence: {signal.confidence:.0f}%\n"
            f"⏱️ Timeframe: {signal.timeframe}\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"📈 Tech Score: {signal.tech_score:.0f}/100\n"
            f"📰 Sentiment: {signal.sentiment_score:.0f}/100\n"
        )
        if signal.reasons:
            msg += f"\n<b>Alasan:</b>\n" + "\n".join(f"  {r}" for r in signal.reasons[:3])
        if signal.warnings:
            msg += f"\n\n<b>⚠️ Peringatan:</b>\n" + "\n".join(f"  {w}" for w in signal.warnings)
        msg += f"\n\n🕐 {datetime.now().strftime('%d/%m/%Y %H:%M')} WIB"
        self.send(msg)

    def send_order_executed(self, ticker: str, action: str, price: float,
                            lots: int, mode: str = "paper"):
        mode_tag = "📋 PAPER" if mode == "paper" else "💸 LIVE"
        msg = (
            f"{'✅' if 'BUY' in action else '💸'} <b>ORDER EXECUTED</b> [{mode_tag}]\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"📌 Saham  : <b>{ticker}</b>\n"
            f"🔄 Action : <b>{action}</b>\n"
            f"💰 Harga  : Rp {price:,.0f}\n"
            f"📦 Lots   : {lots} lot\n"
            f"💵 Total  : Rp {price * lots * 100:,.0f}\n"
            f"🕐 {datetime.now().strftime('%d/%m/%Y %H:%M')} WIB"
        )
        self.send(msg)

    def send_sl_tp_triggered(self, ticker: str, reason: str, pnl: float):
        emoji = "💰" if pnl > 0 else "📉"
        msg = (
            f"{emoji} <b>{reason} TRIGGERED</b>\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"📌 Saham : <b>{ticker}</b>\n"
            f"💵 P&L   : <b>Rp {pnl:+,.0f}</b>\n"
            f"🕐 {datetime.now().strftime('%d/%m/%Y %H:%M')} WIB"
        )
        self.send(msg)

    def send_daily_summary(self, portfolio: dict):
        pnl = portfolio.get("daily_pnl", 0)
        emoji = "📈" if pnl >= 0 else "📉"
        msg = (
            f"{emoji} <b>DAILY SUMMARY</b> — {datetime.now().strftime('%d/%m/%Y')}\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"💰 Modal Awal : Rp {portfolio.get('capital', 0):,.0f}\n"
            f"📊 Nilai Portfolio: Rp {portfolio.get('portfolio_value', 0):,.0f}\n"
            f"📆 P&L Hari Ini: <b>Rp {pnl:+,.0f}</b>\n"
            f"💎 Total P&L: Rp {portfolio.get('total_pnl', 0):+,.0f}\n"
            f"🏆 Winrate: {portfolio.get('winrate', 0):.1f}%\n"
            f"📋 Total Trade: {portfolio.get('total_trades', 0)} "
            f"(✅{portfolio.get('wins',0)} / ❌{portfolio.get('losses',0)})\n"
            f"📂 Posisi Terbuka: {portfolio.get('open_positions', 0)}"
        )
        self.send(msg)

    def send_risk_alert(self, message: str):
        self.send(f"🚨 <b>RISK ALERT</b>\n{message}")

    def send_geopolitical_alert(self, risk_level: str, summary: str):
        emoji_map = {"low": "🟢", "medium": "🟡", "high": "🟠", "critical": "🔴"}
        emoji = emoji_map.get(risk_level, "⚪")
        msg = (
            f"{emoji} <b>GEOPOLITICAL ALERT: {risk_level.upper()}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"{summary}\n"
            f"🕐 {datetime.now().strftime('%d/%m/%Y %H:%M')} WIB"
        )
        self.send(msg)
