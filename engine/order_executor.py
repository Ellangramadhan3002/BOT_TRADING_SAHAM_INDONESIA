"""
AutoTrader IDX — Order Executor
Eksekusi order ke IPOT atau paper trading
"""
import requests
import json
from datetime import datetime
from loguru import logger


class OrderExecutor:
    def __init__(self, config: dict):
        broker = config.get("broker", {})
        self.broker_name = broker.get("name", "ipot")
        self.simulation_mode = broker.get("simulation_mode", True)
        self.base_url = broker.get("base_url", "")
        self.username = broker.get("username", "")
        self.password = broker.get("password", "")
        self.pin = broker.get("pin", "")
        self.session = requests.Session()
        self.logged_in = False
        self.paper_portfolio = {}
        self.paper_orders = []

    def execute_buy(self, ticker: str, lots: int, price: float,
                    sl: float, tp: float) -> dict:
        """Eksekusi order beli"""
        if self.simulation_mode:
            return self._paper_buy(ticker, lots, price, sl, tp)
        else:
            return self._live_buy(ticker, lots, price)

    def execute_sell(self, ticker: str, lots: int, price: float) -> dict:
        """Eksekusi order jual"""
        if self.simulation_mode:
            return self._paper_sell(ticker, lots, price)
        else:
            return self._live_sell(ticker, lots, price)

    # ===================== PAPER TRADING =====================

    def _paper_buy(self, ticker, lots, price, sl, tp) -> dict:
        order_id = f"PAPER-{datetime.now().strftime('%Y%m%d%H%M%S')}"
        total_value = lots * 100 * price
        commission = total_value * 0.0015  # 0.15% fee beli
        total_cost = total_value + commission

        self.paper_portfolio[ticker] = {
            "lots": lots, "avg_price": price,
            "sl": sl, "tp": tp, "entry_time": datetime.now().isoformat()
        }
        self.paper_orders.append({
            "id": order_id, "ticker": ticker, "action": "BUY",
            "lots": lots, "price": price, "total": total_cost,
            "status": "FILLED", "time": datetime.now().isoformat()
        })
        logger.info(f"📋 PAPER BUY: {lots} lot {ticker} @ {price:,.0f} | Total: Rp {total_cost:,.0f}")
        return {"success": True, "order_id": order_id, "mode": "paper",
                "ticker": ticker, "lots": lots, "price": price, "total": total_cost}

    def _paper_sell(self, ticker, lots, price) -> dict:
        order_id = f"PAPER-{datetime.now().strftime('%Y%m%d%H%M%S')}"
        total_value = lots * 100 * price
        commission = total_value * 0.0025  # 0.25% fee jual

        pnl = 0
        if ticker in self.paper_portfolio:
            avg_price = self.paper_portfolio[ticker]["avg_price"]
            pnl = (price - avg_price) * lots * 100 - commission
            del self.paper_portfolio[ticker]

        logger.info(f"📋 PAPER SELL: {lots} lot {ticker} @ {price:,.0f} | P&L: Rp {pnl:,.0f}")
        return {"success": True, "order_id": order_id, "mode": "paper",
                "ticker": ticker, "lots": lots, "price": price, "pnl": pnl}

    # ===================== LIVE TRADING (IPOT) =====================

    def _login_ipot(self) -> bool:
        """Login ke IPOT API"""
        if self.logged_in:
            return True
        if not self.username or not self.password:
            logger.error("❌ IPOT credentials tidak dikonfigurasi di config.yaml")
            return False
        try:
            # IPOT IndoPremier API endpoint
            resp = self.session.post(f"{self.base_url}/login", json={
                "username": self.username,
                "password": self.password
            }, timeout=10)
            if resp.status_code == 200:
                self.logged_in = True
                logger.info("✅ IPOT login berhasil")
                return True
            else:
                logger.error(f"❌ IPOT login gagal: {resp.status_code}")
                return False
        except Exception as e:
            logger.error(f"❌ IPOT connection error: {e}")
            return False

    def _live_buy(self, ticker, lots, price) -> dict:
        """Order beli ke IPOT (aktifkan setelah dapat API credentials)"""
        logger.warning("⚠️ Live trading ke IPOT belum dikonfigurasi. Jalankan paper mode dulu.")
        logger.warning("📝 Untuk aktivasi: isi config.yaml > broker > username/password/pin")
        # Fallback ke paper
        return self._paper_buy(ticker, lots, price, price*0.97, price*1.06)

    def _live_sell(self, ticker, lots, price) -> dict:
        logger.warning("⚠️ Live trading ke IPOT belum dikonfigurasi.")
        return self._paper_sell(ticker, lots, price)

    def get_account_info(self) -> dict:
        """Info akun broker"""
        if self.simulation_mode:
            return {
                "mode": "PAPER TRADING",
                "broker": "Simulasi",
                "positions": len(self.paper_portfolio),
                "cash": 2000000
            }
        return {"mode": "LIVE", "broker": self.broker_name, "note": "Configure IPOT API"}

    def get_open_orders(self) -> list:
        if self.simulation_mode:
            return [o for o in self.paper_orders if o.get("status") == "PENDING"]
        return []
