"""
AutoTrader IDX - Fetch semua saham BEI dari Yahoo Finance
Jalankan sekali: python data/fetch_all_stocks.py
"""
import json, time, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import yfinance as yf
import requests
from pathlib import Path

# Daftar lengkap saham BEI populer dan aktif (500+ saham)
# Sumber: IDX LQ45, IDX80, Kompas100, dan saham aktif lainnya
SAHAM_BEI = [
    # LQ45 (Blue Chip)
    "AALI","ADRO","AKRA","AMRT","ANTM","ASII","ASRI","BBCA","BBNI","BBRI",
    "BBTN","BFIN","BJBR","BJTM","BKSL","BMRI","BNGA","BNII","BNLI","BRPT",
    "BSDE","BTPS","CPIN","CTRA","EMTK","ERAA","EXCL","GGRM","GOTO","HMSP",
    "HRUM","ICBP","INCO","INDF","INKP","INTP","ISAT","ITMG","JSMR","KLBF",
    "LPPF","LSIP","MAPI","MBMA","MCAS","MDKA","MEDC","MIKA","MNCN","MTEL",
    "PGAS","PGEO","PTBA","PTPP","PWON","SIDO","SMGR","SMRA","SRTG","TAPG",
    "TBIG","TKIM","TLKM","TOWR","TPIA","UNTR","UNVR","WIFI","WIKA","WSKT",
    # IDX80 tambahan
    "ACES","ADHI","AGII","AIMS","AISA","AKSI","ALDO","ALMI","ALTO","AMOR",
    "AMFG","ANJT","APII","APLN","ARNA","ATPK","AUTO","AYLS","BALI","BAPA",
    "BATA","BCAP","BCIC","BEEF","BIRD","BISI","BKDP","BMTR","BNGA","BNBR",
    "BOBA","BOGA","BOSS","BRAM","BRIS","BSIM","BULL","CAKK","CAR","CASH",
    "CBMF","CFIN","CHEM","CLEO","CMNT","CNKO","COAL","COCO","CPRI","CSAP",
    "DAJK","DEWA","DGIK","DKFT","DLTA","DMAS","DOID","DPNS","DRMA","DSSA",
    "DVLA","EKAD","ELSA","ESSA","FAST","FILM","FISH","FITT","FLMC","FOOD",
    "FORU","FPNI","GAMA","GJTL","GLOB","GMTD","GPRA","GSMF","HADE","HEXA",
    "HITS","HKMU","HOME","HRTA","HTAN","IATA","IBST","ICBP","IGAR","IKAN",
    "IMJS","IMPC","INAF","INCI","INDS","INDX","INDY","INKP","INPP","IPCC",
    "IPCM","IPOL","ISSP","JAWA","JKON","JMAS","JPFA","JRPT","KAEF","KBAG",
    "KBLI","KDSI","KEJU","KIJA","KINO","KMTR","KOBX","KOPI","KPIG","KRAS",
    "LCKM","LINK","LMSH","LPKR","LPLI","LTLS","LUCK","MABA","MAIN","MAMI",
    "MAPA","MBSS","MBTO","MCOL","MERK","META","MFIN","MFMI","MGNA","MILK",
    "MITI","MKNT","MLPT","MMIX","MNCN","MOLI","MPMX","MPOW","MPPA","MPRO",
    "MRAT","MREI","MSIN","MSKY","MTEL","MTLA","MTON","MTSM","MYOH","NASI",
    "NATO","NELY","NETS","NICK","NIKL","NIRO","NISP","NOBU","NRCA","NSSS",
    "NUSA","NZIA","OASA","OBMD","OILS","OMRE","OPMS","PANI","PANR","PARA",
    "PCAR","PDES","PEHA","PGAS","PGJO","PGLI","PGUN","PICO","PJAA","PKPK",
    "PLAN","PNBS","PNIN","PNLF","PNSE","POLA","POLL","POLY","POOL","PORT",
    "POSA","PPRE","PRAS","PRDA","PRIM","PSAB","PSGO","PTSN","PUDP","PURE",
    "PVCL","PYFA","RAAM","RBMS","RDTX","REAL","RELI","RIMO","ROTI","RUIS",
    "SAFE","SAME","SAMF","SATU","SBAT","SCCO","SCMA","SDPC","SGER","SHIP",
    "SILO","SIMP","SINI","SIPD","SKLT","SLIS","SMCB","SMDM","SONA","SOHO",
    "SPMA","SPTO","SRSN","SSIA","SSMS","SSTM","STAR","STRK","STTP","SUGI",
    "SULI","SWAT","TARA","TAXI","TBLA","TELE","TFCO","TGKA","TINS","TIRA",
    "TMAS","TNCA","TNKM","TOPS","TOTL","TOYS","TPIA","TRJA","TRST","TSPC",
    "TUFI","UANG","UCID","ULTJ","UNIC","UNIT","UNSP","VICO","VINS","VIVA",
    "VOKS","VRNA","WAPO","WEHA","WEGE","WICO","WIIM","WTON","YPAS","YULE",
]

def fetch_stock_info(ticker_jk: str) -> dict:
    """Ambil info saham dari Yahoo Finance"""
    try:
        t = yf.Ticker(ticker_jk)
        hist = t.history(period="5d", interval="1d")
        if hist.empty:
            return None
        
        price = float(hist['Close'].iloc[-1])
        prev  = float(hist['Close'].iloc[-2]) if len(hist) > 1 else price
        vol   = float(hist['Volume'].iloc[-1])
        chg   = ((price - prev) / prev * 100) if prev > 0 else 0
        
        info = {}
        try:
            raw = t.info
            info = {
                "name": raw.get("longName", ticker_jk.replace(".JK","")),
                "sector": raw.get("sector", ""),
                "market_cap": raw.get("marketCap", 0),
                "per": round(raw.get("trailingPE", 0) or 0, 2),
                "pbv": round(raw.get("priceToBook", 0) or 0, 2),
            }
        except:
            info = {"name": ticker_jk.replace(".JK",""), "sector": "", "market_cap": 0, "per": 0, "pbv": 0}
        
        return {
            "ticker": ticker_jk,
            "code": ticker_jk.replace(".JK",""),
            "name": info["name"],
            "sector": info["sector"],
            "price": round(price, 0),
            "prev_close": round(prev, 0),
            "change_pct": round(chg, 2),
            "volume": int(vol),
            "market_cap": info["market_cap"],
            "per": info["per"],
            "pbv": info["pbv"],
            "tradeable": price > 0 and vol > 0
        }
    except Exception as e:
        return None

def main():
    print(f"[INFO] Fetching {len(SAHAM_BEI)} saham BEI dari Yahoo Finance...")
    print("[INFO] Ini mungkin memakan waktu 10-15 menit...")
    
    output_dir = Path(__file__).parent
    quick_list = []
    full_list  = []
    
    for i, code in enumerate(SAHAM_BEI):
        ticker = f"{code}.JK"
        print(f"  [{i+1}/{len(SAHAM_BEI)}] {ticker}...", end=" ", flush=True)
        info = fetch_stock_info(ticker)
        if info and info["tradeable"]:
            quick_list.append({
                "ticker": ticker,
                "code": code,
                "name": info["name"],
                "sector": info["sector"],
                "price": info["price"],
                "change_pct": info["change_pct"],
                "volume": info["volume"],
            })
            full_list.append(info)
            print(f"Rp {info['price']:,.0f} ({info['change_pct']:+.2f}%)")
        else:
            print("SKIP")
        
        # Rate limit agar tidak diblokir
        if (i + 1) % 20 == 0:
            print(f"\n[INFO] Istirahat 5 detik... ({i+1}/{len(SAHAM_BEI)} selesai)\n")
            time.sleep(5)
        else:
            time.sleep(0.3)
    
    # Simpan hasil
    with open(output_dir / "all_stocks.json", "w", encoding="utf-8") as f:
        json.dump({"total": len(full_list), "stocks": full_list}, f, indent=2, ensure_ascii=False)
    
    with open(output_dir / "quick_prices.json", "w", encoding="utf-8") as f:
        json.dump(quick_list, f, indent=2, ensure_ascii=False)
    
    print(f"\n[DONE] {len(full_list)} saham berhasil di-fetch")
    print(f"[DONE] Tersimpan di: data/all_stocks.json dan data/quick_prices.json")

if __name__ == "__main__":
    main()
