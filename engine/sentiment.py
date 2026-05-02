"""
AutoTrader IDX — Sentiment & Geopolitical Analysis Engine
Menganalisis sentimen dari: GDELT, Crisis Group, Geopolitical Monitor,
World Monitor, Detik Finance, Bisnis.com, Kontan
"""
import feedparser
import requests
import json
import re
from datetime import datetime, timedelta
from loguru import logger
from dataclasses import dataclass
from typing import List, Dict
import time


BULLISH_KEYWORDS = [
    "naik","rally","bullish","rebound","recovery","positive","growth","profit",
    "ekspansi","optimis","investasi masuk","foreign buy","net buy","dividen",
    "kinerja bagus","laba naik","revenue naik","akuisisi","merger","ipo",
    "stimulus","rate cut","suku bunga turun","rupiah menguat","ihsg hijau",
    "ceasefire","perdamaian","trade deal","deal","kesepakatan","mou"
]

BEARISH_KEYWORDS = [
    "turun","crash","bearish","jual","sell off","negatif","resesi","defisit",
    "inflasi","perang","war","konflik","sanksi","sanction","krisis","crisis",
    "rugi","kerugian","bangkrut","delisting","fraud","korupsi","ihsg merah",
    "foreign sell","net sell","rupiah melemah","suku bunga naik","rate hike",
    "tariff","tarif","bea masuk","embargo","default","gagal bayar"
]

INDONESIA_KEYWORDS = [
    "indonesia","jakarta","ihsg","bei","bursa","rupiah","idr","bi rate",
    "bank indonesia","ojk","saham","idx","jse"
]


@dataclass
class NewsItem:
    title: str
    source: str
    url: str
    published: str
    sentiment: float    # -1.0 (bearish) to +1.0 (bullish)
    relevance: float    # 0-1 relevansi dengan pasar Indonesia
    tags: List[str]


@dataclass
class SentimentResult:
    score: float        # 0-100 (50=neutral, >50=bullish, <50=bearish)
    action: str         # BUY/SELL/HOLD
    news_count: int
    top_news: List[NewsItem]
    geopolitical_risk: str    # low/medium/high/critical
    indonesia_sentiment: float
    global_sentiment: float
    summary: str


class SentimentAnalyzer:
    def __init__(self, config: dict):
        self.config = config.get("sentiment", {})
        self.sources = self.config.get("sources", {})
        self.cache = {}
        self.cache_ttl = {}

    def analyze(self) -> SentimentResult:
        """Analisis sentimen gabungan dari semua sumber"""
        all_news = []

        # Fetch dari semua sumber
        all_news.extend(self._fetch_rss("crisis_group"))
        all_news.extend(self._fetch_rss("geopolitical_monitor"))
        all_news.extend(self._fetch_rss("world_monitor"))
        all_news.extend(self._fetch_rss("detik_finance"))
        all_news.extend(self._fetch_rss("bisnis_com"))
        all_news.extend(self._fetch_rss("kontan"))
        all_news.extend(self._fetch_gdelt())

        if not all_news:
            logger.warning("⚠️ No news fetched, using neutral sentiment")
            return self._neutral_result()

        # Filter & score
        scored = [n for n in all_news if n is not None]
        scored.sort(key=lambda x: x.relevance, reverse=True)

        # Hitung skor
        indonesia_scores = [n.sentiment for n in scored if n.relevance > 0.5]
        global_scores = [n.sentiment for n in scored]

        indo_avg = sum(indonesia_scores)/len(indonesia_scores) if indonesia_scores else 0
        global_avg = sum(global_scores)/len(global_scores) if global_scores else 0

        # Combined score 0-100
        combined = 50 + (indo_avg * 30) + (global_avg * 20)
        combined = max(0, min(100, combined))

        geo_risk = self._assess_geopolitical_risk(scored)
        action = "BUY" if combined >= 60 else ("SELL" if combined <= 40 else "HOLD")

        # Jika risiko geopolitical tinggi, override ke HOLD/SELL
        if geo_risk == "critical":
            action = "SELL"
            combined = min(combined, 35)
        elif geo_risk == "high":
            combined = min(combined, 45)
            if action == "BUY": action = "HOLD"

        summary = self._generate_summary(scored, indo_avg, global_avg, geo_risk)
        top5 = scored[:5]

        logger.info(f"📰 Sentiment: score={combined:.1f} action={action} news={len(scored)} geo_risk={geo_risk}")

        return SentimentResult(
            score=round(combined, 1),
            action=action,
            news_count=len(scored),
            top_news=top5,
            geopolitical_risk=geo_risk,
            indonesia_sentiment=round(indo_avg, 3),
            global_sentiment=round(global_avg, 3),
            summary=summary
        )

    def _fetch_rss(self, source_name: str) -> List[NewsItem]:
        """Fetch dan parse RSS feed"""
        src = self.sources.get(source_name, {})
        if not src.get("enabled", False):
            return []

        url = src.get("rss_url", "")
        if not url:
            return []

        # Cache check
        cache_key = source_name
        if cache_key in self.cache_ttl:
            if (datetime.now() - self.cache_ttl[cache_key]).seconds < 900:  # 15 menit
                return self.cache.get(cache_key, [])

        try:
            logger.info(f"📡 Fetching RSS: {source_name}")
            feed = feedparser.parse(url)
            news_items = []
            for entry in feed.entries[:20]:
                title = getattr(entry, 'title', '')
                url_item = getattr(entry, 'link', '')
                published = getattr(entry, 'published', str(datetime.now()))
                summary = getattr(entry, 'summary', '') or getattr(entry, 'description', '')
                text = f"{title} {summary}"
                sentiment = self._analyze_text_sentiment(text)
                relevance = self._calc_relevance(text, source_name)
                tags = self._extract_tags(text)
                news_items.append(NewsItem(
                    title=title[:200],
                    source=source_name,
                    url=url_item,
                    published=published,
                    sentiment=sentiment,
                    relevance=relevance,
                    tags=tags
                ))
            self.cache[cache_key] = news_items
            self.cache_ttl[cache_key] = datetime.now()
            return news_items
        except Exception as e:
            logger.error(f"❌ RSS error {source_name}: {e}")
            return self.cache.get(cache_key, [])

    def _fetch_gdelt(self) -> List[NewsItem]:
        """Fetch dari GDELT API"""
        if not self.sources.get("gdelt", {}).get("enabled", False):
            return []

        cache_key = "gdelt"
        if cache_key in self.cache_ttl:
            if (datetime.now() - self.cache_ttl[cache_key]).seconds < 1800:
                return self.cache.get(cache_key, [])

        queries = [
            "Indonesia economy stock market",
            "IHSG Jakarta Stock Exchange",
            "geopolitical risk Asia economy"
        ]
        all_items = []
        for query in queries:
            try:
                url = f"https://api.gdeltproject.org/api/v2/doc/doc"
                params = {
                    "query": query,
                    "mode": "artlist",
                    "maxrecords": "10",
                    "format": "json",
                    "startdatetime": (datetime.now() - timedelta(days=2)).strftime("%Y%m%d%H%M%S")
                }
                resp = requests.get(url, params=params, timeout=15)
                if resp.status_code == 200:
                    data = resp.json()
                    articles = data.get("articles", [])
                    for art in articles:
                        title = art.get("title", "")
                        url_art = art.get("url", "")
                        seendate = art.get("seendate", "")
                        text = f"{title}"
                        sentiment = self._analyze_text_sentiment(text)
                        relevance = self._calc_relevance(text, "gdelt")
                        all_items.append(NewsItem(
                            title=title[:200],
                            source="gdelt",
                            url=url_art,
                            published=seendate,
                            sentiment=sentiment,
                            relevance=relevance,
                            tags=self._extract_tags(text)
                        ))
                time.sleep(1)
            except Exception as e:
                logger.error(f"❌ GDELT error: {e}")

        self.cache[cache_key] = all_items
        self.cache_ttl[cache_key] = datetime.now()
        return all_items

    def _analyze_text_sentiment(self, text: str) -> float:
        """Analisis sentimen teks sederhana berbasis kata kunci"""
        text_lower = text.lower()
        bull_count = sum(1 for kw in BULLISH_KEYWORDS if kw in text_lower)
        bear_count = sum(1 for kw in BEARISH_KEYWORDS if kw in text_lower)
        total = bull_count + bear_count
        if total == 0:
            return 0.0
        return (bull_count - bear_count) / total

    def _calc_relevance(self, text: str, source: str) -> float:
        """Hitung relevansi berita dengan pasar Indonesia"""
        text_lower = text.lower()
        # Sumber Indonesia = langsung relevan
        if source in ["detik_finance", "bisnis_com", "kontan"]:
            return 0.9
        # Cek keyword Indonesia
        indo_count = sum(1 for kw in INDONESIA_KEYWORDS if kw in text_lower)
        if indo_count >= 2: return 0.8
        if indo_count == 1: return 0.5
        # Geopolitical: relevan tapi indirect
        if source in ["crisis_group", "geopolitical_monitor", "world_monitor", "gdelt"]:
            return 0.3
        return 0.1

    def _extract_tags(self, text: str) -> List[str]:
        tags = []
        text_lower = text.lower()
        tag_map = {
            "war": ["war","perang","konflik","conflict","military"],
            "economy": ["economy","ekonomi","gdp","growth","inflasi"],
            "trade": ["trade","tariff","export","import","ekspor","impor"],
            "politics": ["election","pemilu","politik","policy","kebijakan"],
            "commodities": ["oil","minyak","coal","batubara","cpo","nikel","gold","emas"],
            "crisis": ["crisis","krisis","crash","collapse","bangkrut"],
            "indonesia": ["indonesia","jakarta","ihsg","rupiah"],
        }
        for tag, keywords in tag_map.items():
            if any(kw in text_lower for kw in keywords):
                tags.append(tag)
        return tags

    def _assess_geopolitical_risk(self, news_items: List[NewsItem]) -> str:
        """Nilai risiko geopolitical saat ini"""
        war_count = sum(1 for n in news_items if "war" in n.tags)
        crisis_count = sum(1 for n in news_items if "crisis" in n.tags)
        trade_conflict = sum(1 for n in news_items if "trade" in n.tags and n.sentiment < -0.3)
        risk_score = war_count * 3 + crisis_count * 2 + trade_conflict
        if risk_score >= 10: return "critical"
        if risk_score >= 6:  return "high"
        if risk_score >= 3:  return "medium"
        return "low"

    def _generate_summary(self, news, indo_avg, global_avg, geo_risk) -> str:
        if geo_risk == "critical":
            return "⚠️ RISIKO TINGGI: Ketidakstabilan geopolitical global terdeteksi. Disarankan HOLD atau kurangi eksposur."
        elif geo_risk == "high":
            return f"⚡ Risiko geopolitical meningkat. Sentimen Indonesia: {'positif' if indo_avg > 0 else 'negatif'}."
        elif indo_avg > 0.3:
            return f"📈 Sentimen Indonesia sangat positif ({len(news)} berita). Kondisi pasar mendukung."
        elif indo_avg < -0.3:
            return f"📉 Sentimen Indonesia negatif ({len(news)} berita). Pasar berpotensi koreksi."
        return f"📊 Sentimen netral. {len(news)} berita dianalisis. Tunggu konfirmasi teknikal."

    def _neutral_result(self) -> SentimentResult:
        return SentimentResult(
            score=50.0, action="HOLD", news_count=0, top_news=[],
            geopolitical_risk="low", indonesia_sentiment=0.0,
            global_sentiment=0.0, summary="📊 Tidak ada data sentimen tersedia saat ini."
        )
