"""
AutoTrader IDX - Main Entry Point
Jalankan: python run.py
"""
import sys, os, threading, time, webbrowser, yaml, json
# Fix Windows encoding
if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')
from pathlib import Path
from loguru import logger
from datetime import datetime
import schedule

# Setup logging
logger.remove()
logger.add(sys.stderr, level="INFO", format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | {message}")
logger.add("logs/autotrader_{time:YYYY-MM-DD}.log", rotation="1 day", retention="7 days", level="DEBUG")

def load_config():
    with open("config.yaml", "r") as f:
        return yaml.safe_load(f)

def init_data_dir():
    for d in ["data/cache", "data", "logs", "models"]:
        Path(d).mkdir(parents=True, exist_ok=True)

def print_banner():
    print("""
+====================================================+
|          AutoTrader IDX v1.0.0                     |
|   Automated Trading System - Bursa Efek Indonesia  |
+====================================================+
    """)

def run_trading_engine(config):
    """Loop utama trading engine"""
    try:
        from engine.data_manager import DataManager
        from engine.technical import TechnicalAnalyzer
        from engine.sentiment import SentimentAnalyzer
        from engine.signal_engine import SignalEngine
        from engine.risk_manager import RiskManager
        from engine.order_executor import OrderExecutor
        from engine.telegram_notif import TelegramNotifier
        from dashboard.server import update_state, get_state_ref

        logger.info("🔧 Inisialisasi engine komponen...")
        data_mgr  = DataManager(config)
        tech      = TechnicalAnalyzer(config)
        sentiment = SentimentAnalyzer(config)
        signals   = SignalEngine(config)
        risk      = RiskManager(config)
        executor  = OrderExecutor(config)
        telegram  = TelegramNotifier(config)

        # Load watchlist
        with open("data/saham_idx.json") as f:
            idx_data = json.load(f)
        watchlist = config.get("watchlist_default", [])
        update_state("watchlist", watchlist)

        logger.info(f"📋 Watchlist: {len(watchlist)} saham")
        logger.info(f"💰 Modal: Rp {config['capital']['total']:,.0f}")
        logger.info(f"🤖 Mode: {config.get('trading_mode','paper').upper()}")

        telegram.send("🚀 <b>AutoTrader IDX Aktif!</b>\n"
                     f"💰 Modal: Rp {config['capital']['total']:,.0f}\n"
                     f"📋 Watchlist: {len(watchlist)} saham\n"
                     f"🔄 Mode: {config.get('trading_mode','paper').upper()}")

        def run_scan():
            """Scan semua saham dan generate sinyal"""
            logger.info("🔍 Mulai scan pasar...")
            try:
                # Analisis sentimen
                logger.info("📰 Menganalisis sentimen & berita...")
                sent_result = sentiment.analyze()
                update_state("sentiment", {
                    "score": sent_result.score,
                    "action": sent_result.action,
                    "geopolitical_risk": sent_result.geopolitical_risk,
                    "indonesia_sentiment": sent_result.indonesia_sentiment,
                    "global_sentiment": sent_result.global_sentiment,
                    "summary": sent_result.summary,
                    "news_count": sent_result.news_count
                })
                news_list = [{
                    "title": n.title, "source": n.source, "url": n.url,
                    "sentiment": n.sentiment, "relevance": n.relevance, "tags": n.tags
                } for n in sent_result.top_news]
                update_state("news", news_list)

                # Alert geopolitical
                if sent_result.geopolitical_risk in ["high","critical"]:
                    telegram.send_geopolitical_alert(sent_result.geopolitical_risk, sent_result.summary)

                # Scan teknikal
                style = config.get("trading_style","swing")
                active_signals = signals.scan_all(
                    watchlist, data_mgr, tech, sent_result, style)

                sigs_out = []
                for sig in active_signals:
                    # Risk check
                    rc = risk.check_trade(sig.ticker, sig.entry_price, sig.action)
                    if not rc.allowed:
                        logger.warning(f"⛔ {sig.ticker} blocked: {rc.reason}")
                        continue

                    # Auto-execute
                    state_ref = get_state_ref()
                    if state_ref.get("auto_execute", False):
                        result = executor.execute_buy(
                            sig.ticker, sig.lots_recommended,
                            sig.entry_price, sig.stop_loss, sig.take_profit
                        ) if "BUY" in sig.action else executor.execute_sell(
                            sig.ticker, sig.lots_recommended, sig.entry_price)
                        if result.get("success"):
                            risk.record_entry(sig.ticker, sig.action,
                                            sig.entry_price, sig.lots_recommended,
                                            sig.stop_loss, sig.take_profit,
                                            config.get("trading_mode","paper"))
                            telegram.send_order_executed(
                                sig.ticker, sig.action, sig.entry_price,
                                sig.lots_recommended, config.get("trading_mode","paper"))

                    # Kirim sinyal ke Telegram
                    telegram.send_signal(sig)

                    sigs_out.append({
                        "ticker": sig.ticker, "action": sig.action,
                        "entry_price": sig.entry_price, "stop_loss": sig.stop_loss,
                        "take_profit": sig.take_profit, "confidence": sig.confidence,
                        "lots_recommended": sig.lots_recommended,
                        "risk_amount": sig.risk_amount, "reward_amount": sig.reward_amount,
                        "tech_score": sig.tech_score, "sentiment_score": sig.sentiment_score,
                        "overall_score": sig.overall_score, "timeframe": sig.timeframe,
                        "reasons": sig.reasons, "warnings": sig.warnings
                    })

                update_state("signals", sigs_out)
                update_state("last_scan", datetime.now().isoformat())

                # Update portfolio
                portfolio = risk.get_portfolio_summary()
                update_state("portfolio", portfolio)

                # Check SL/TP
                prices = {t: data_mgr.get_current_price(t) for t in watchlist}
                triggered = risk.check_sl_tp(prices)
                for t in triggered:
                    result = risk.record_exit(t["ticker"], t["price"], t["reason"])
                    if result.get("success"):
                        telegram.send_sl_tp_triggered(t["ticker"], t["reason"], result.get("pnl",0))

                logger.info(f"✅ Scan selesai: {len(sigs_out)} sinyal aktif")
            except Exception as e:
                logger.error(f"❌ Scan error: {e}")
                import traceback; traceback.print_exc()

        # Jadwal scan
        scan_interval = 60 if config.get("trading_style") == "scalping" else 300
        schedule.every(scan_interval).seconds.do(run_scan)

        # Daily summary pukul 16:00
        schedule.every().day.at("16:00").do(
            lambda: telegram.send_daily_summary(risk.get_portfolio_summary()))

        # Jalankan scan pertama
        time.sleep(5)
        run_scan()

        # Loop
        while True:
            schedule.run_pending()
            time.sleep(10)

    except ImportError as e:
        logger.error(f"❌ Import error: {e}")
        logger.error("💡 Jalankan: pip install -r requirements.txt")
    except Exception as e:
        logger.error(f"❌ Engine error: {e}")
        import traceback; traceback.print_exc()


def main():
    print_banner()
    init_data_dir()
    config = load_config()

    logger.info(f"📂 Working dir: {os.getcwd()}")
    logger.info(f"🐍 Python: {sys.version.split()[0]}")
    logger.info(f"⚙️  Mode: {config.get('trading_mode','paper').upper()}")

    # Start trading engine di background thread
    engine_thread = threading.Thread(target=run_trading_engine, args=(config,), daemon=True)
    engine_thread.start()

    # Buka browser
    host = config.get("dashboard",{}).get("host","0.0.0.0")
    port = config.get("dashboard",{}).get("port", 8080)
    if config.get("dashboard",{}).get("auto_open_browser", True):
        threading.Timer(2.0, lambda: webbrowser.open(f"http://localhost:{port}")).start()

    logger.info(f"🌐 Dashboard: http://localhost:{port}")
    logger.info("📌 Tekan Ctrl+C untuk berhenti\n")

    # Start web server (blocking)
    try:
        from dashboard.server import run_server
        run_server(host=host, port=port)
    except KeyboardInterrupt:
        logger.info("🛑 AutoTrader IDX dihentikan")


if __name__ == "__main__":
    main()
