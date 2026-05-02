"""
AutoTrader IDX — Risk Manager
Manajemen risiko untuk modal Rp 2.000.000
"""
from dataclasses import dataclass
from datetime import datetime, date
from loguru import logger
import sqlite3


@dataclass
class RiskCheck:
    allowed: bool
    reason: str
    max_lots: int
    risk_amount: float


class RiskManager:
    def __init__(self, config: dict):
        cap = config.get("capital", {})
        self.total_capital = cap.get("total", 2000000)
        self.max_per_trade_pct = cap.get("max_per_trade_pct", 0.10)
        self.max_open_positions = cap.get("max_open_positions", 5)
        self.daily_loss_limit_pct = cap.get("daily_loss_limit_pct", 0.05)
        self.sl_pct = cap.get("stop_loss_pct", 0.03)
        self.db_path = "data/trades.db"
        self._init_db()

    def _init_db(self):
        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()
            c.execute('''CREATE TABLE IF NOT EXISTS trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT, action TEXT, price REAL, lots INTEGER,
                sl REAL, tp REAL, status TEXT,
                entry_time TEXT, exit_time TEXT,
                pnl REAL, pnl_pct REAL, mode TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )''')
            c.execute('''CREATE TABLE IF NOT EXISTS portfolio (
                ticker TEXT PRIMARY KEY,
                lots INTEGER, avg_price REAL,
                entry_time TEXT, sl REAL, tp REAL,
                mode TEXT
            )''')
            conn.commit()
            conn.close()
        except Exception as e:
            logger.error(f"DB init error: {e}")

    def check_trade(self, ticker: str, price: float, action: str) -> RiskCheck:
        """Cek apakah trade diperbolehkan oleh risk manager"""
        # 1. Cek daily loss limit
        daily_pnl = self._get_daily_pnl()
        if daily_pnl < -(self.total_capital * self.daily_loss_limit_pct):
            return RiskCheck(False, f"🛑 Daily loss limit tercapai ({daily_pnl:,.0f})", 0, 0)

        # 2. Cek max open positions
        open_pos = self._get_open_positions()
        if len(open_pos) >= self.max_open_positions:
            return RiskCheck(False, f"🛑 Max {self.max_open_positions} posisi terbuka tercapai", 0, 0)

        # 3. Cek apakah sudah punya posisi di saham ini
        if ticker in [p['ticker'] for p in open_pos]:
            return RiskCheck(False, f"🛑 Sudah ada posisi terbuka di {ticker}", 0, 0)

        # 4. Hitung lots maksimal
        max_invest = self.total_capital * self.max_per_trade_pct
        max_lots = max(1, int(max_invest / (price * 100)))
        risk_amount = max_lots * 100 * price * self.sl_pct

        if price * 100 > self.total_capital:  # Bahkan 1 lot terlalu mahal
            return RiskCheck(False, f"🛑 Harga saham terlalu tinggi untuk modal (1 lot = Rp {price*100:,.0f})", 0, 0)

        return RiskCheck(True, "✅ Trade diperbolehkan", max_lots, round(risk_amount))

    def record_entry(self, ticker: str, action: str, price: float, lots: int,
                     sl: float, tp: float, mode: str = "paper") -> int:
        """Catat trade baru ke database"""
        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()
            c.execute('''INSERT INTO trades (ticker, action, price, lots, sl, tp, status, entry_time, mode)
                         VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?)''',
                      (ticker, action, price, lots, sl, tp, datetime.now().isoformat(), mode))
            trade_id = c.lastrowid
            # Update portfolio
            c.execute('''INSERT OR REPLACE INTO portfolio (ticker, lots, avg_price, entry_time, sl, tp, mode)
                         VALUES (?, ?, ?, ?, ?, ?, ?)''',
                      (ticker, lots, price, datetime.now().isoformat(), sl, tp, mode))
            conn.commit()
            conn.close()
            logger.info(f"📝 Trade recorded: {action} {lots} lot {ticker} @ {price:,.0f}")
            return trade_id
        except Exception as e:
            logger.error(f"DB record error: {e}")
            return -1

    def record_exit(self, ticker: str, exit_price: float, reason: str = "manual") -> dict:
        """Catat penutupan posisi"""
        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()
            c.execute('SELECT id, action, price, lots FROM trades WHERE ticker=? AND status="open"', (ticker,))
            row = c.fetchone()
            if not row:
                return {"success": False, "msg": "Tidak ada posisi terbuka"}

            trade_id, action, entry_price, lots = row
            if action == "BUY":
                pnl = (exit_price - entry_price) * lots * 100
            else:
                pnl = (entry_price - exit_price) * lots * 100
            pnl_pct = (exit_price - entry_price) / entry_price * 100

            c.execute('''UPDATE trades SET status=?, exit_time=?, pnl=?, pnl_pct=?
                         WHERE id=?''', (reason, datetime.now().isoformat(), pnl, pnl_pct, trade_id))
            c.execute('DELETE FROM portfolio WHERE ticker=?', (ticker,))
            conn.commit()
            conn.close()

            emoji = "💰" if pnl > 0 else "📉"
            logger.info(f"{emoji} Trade closed: {ticker} PnL=Rp {pnl:,.0f} ({pnl_pct:.2f}%)")
            return {"success": True, "pnl": pnl, "pnl_pct": pnl_pct, "reason": reason}
        except Exception as e:
            logger.error(f"DB exit error: {e}")
            return {"success": False, "msg": str(e)}

    def check_sl_tp(self, current_prices: dict) -> list:
        """Cek apakah ada posisi yang kena SL atau TP"""
        triggered = []
        positions = self._get_open_positions()
        for pos in positions:
            ticker = pos['ticker']
            price = current_prices.get(ticker, 0)
            if price <= 0:
                continue
            if pos['action'] == 'BUY':
                if price <= pos['sl']:
                    triggered.append({"ticker": ticker, "reason": "STOP_LOSS", "price": price})
                elif price >= pos['tp']:
                    triggered.append({"ticker": ticker, "reason": "TAKE_PROFIT", "price": price})
            else:  # SELL
                if price >= pos['sl']:
                    triggered.append({"ticker": ticker, "reason": "STOP_LOSS", "price": price})
                elif price <= pos['tp']:
                    triggered.append({"ticker": ticker, "reason": "TAKE_PROFIT", "price": price})
        return triggered

    def get_portfolio_summary(self) -> dict:
        """Summary portfolio saat ini"""
        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()
            c.execute('SELECT COUNT(*) FROM portfolio')
            open_pos = c.fetchone()[0]
            c.execute('SELECT SUM(pnl) FROM trades WHERE date(created_at)=date("now")')
            daily_pnl = c.fetchone()[0] or 0
            c.execute('SELECT SUM(pnl) FROM trades WHERE status != "open"')
            total_pnl = c.fetchone()[0] or 0
            c.execute('SELECT COUNT(*) FROM trades WHERE pnl > 0 AND status != "open"')
            wins = c.fetchone()[0]
            c.execute('SELECT COUNT(*) FROM trades WHERE pnl <= 0 AND status != "open"')
            losses = c.fetchone()[0]
            conn.close()
            total_trades = wins + losses
            winrate = (wins / total_trades * 100) if total_trades > 0 else 0
            return {
                "capital": self.total_capital,
                "open_positions": open_pos,
                "daily_pnl": round(daily_pnl),
                "total_pnl": round(total_pnl),
                "total_trades": total_trades,
                "wins": wins,
                "losses": losses,
                "winrate": round(winrate, 1),
                "portfolio_value": self.total_capital + total_pnl
            }
        except Exception as e:
            logger.error(f"Portfolio summary error: {e}")
            return {"capital": self.total_capital, "open_positions": 0, "daily_pnl": 0,
                    "total_pnl": 0, "total_trades": 0, "wins": 0, "losses": 0,
                    "winrate": 0, "portfolio_value": self.total_capital}

    def _get_daily_pnl(self) -> float:
        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()
            c.execute('SELECT SUM(pnl) FROM trades WHERE date(exit_time)=date("now") AND status != "open"')
            result = c.fetchone()[0]
            conn.close()
            return result or 0.0
        except:
            return 0.0

    def _get_open_positions(self) -> list:
        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()
            c.execute('SELECT ticker, lots, avg_price, sl, tp FROM portfolio')
            rows = c.fetchall()
            conn.close()
            return [{"ticker": r[0], "lots": r[1], "avg_price": r[2],
                     "sl": r[3], "tp": r[4], "action": "BUY"} for r in rows]
        except:
            return []
