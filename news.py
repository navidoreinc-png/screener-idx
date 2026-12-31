"""Sentimen berita: judul Google News 14 hari terakhir dinilai dengan kamus kata Bahasa Indonesia.
Kasar tapi transparan; dipakai sebagai pelengkap katalis, bukan pengganti membaca beritanya."""
import re, time, math, urllib.parse, requests, xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
POS = """naik menguat melonjak melesat meroket terbang rebound rekor tumbuh laba untung cuan buyback akuisisi borong akumulasi overweight buy beli kontrak ekspansi dividen positif prospektif cerah pulih bangkit optimistis kerek dongkrak katalis tertinggi moncer net-buy""".split()
NEG = """turun melemah anjlok ambles rontok jeblok longsor merosot tertekan terkoreksi koreksi rugi merugi gugatan pkpu suspensi suspend uma sanksi denda default utang jual lepas divestasi underweight waspada risiko ancam terancam tekan gerus menggerus pangkas negatif terendah memerah arb delisting korupsi net-sell""".split()
def score_title(t):
    t = t.lower().replace("net buy", "net-buy").replace("net sell", "net-sell"); w = re.findall(r"[a-z\-]+", t)
    a, b = sum(x in POS for x in w), sum(x in NEG for x in w)
    return 0.0 if a+b == 0 else (a-b)/(a+b)
def fetch(code, now=None, days=14):
    now = now or datetime.now(timezone.utc)
    u = "https://news.google.com/rss/search?q=" + urllib.parse.quote(f"saham {code} when:{days}d") + "&hl=id&gl=ID&ceid=ID:id"
    for i in range(3):
        try:
            r = requests.get(u, timeout=20, headers={"User-Agent": "Mozilla/5.0"}); r.raise_for_status(); break
        except Exception: time.sleep(2+3*i)
    else: return code, None, []
    out = []
    for it in ET.fromstring(r.content).iter("item"):
        t = it.findtext("title") or ""
        if not re.search(rf"\b{code}\b", t) or re.search(r"Milik Siapa|Kapitalisasi Pasar|BVB:", t): continue   # buang judul SEO
        d = parsedate_to_datetime(it.findtext("pubDate")); age = (now-d).total_seconds()/86400
        if 0 <= age <= days: out.append(dict(judul=t, tanggal=d.strftime("%Y-%m-%d"), url=it.findtext("link"), skor=score_title(t), umur=age))
    out.sort(key=lambda x: x["umur"])
    w = [math.exp(-x["umur"]/5) for x in out]
    s = sum(a*x["skor"] for a, x in zip(w, out))/(sum(w)+1.5) if out else 0.0     # +1.5: sedikit berita -> ditarik ke netral
    return code, s, out[:30]
def fetch_all(codes, workers=4):
    with ThreadPoolExecutor(workers) as ex: res = list(ex.map(fetch, codes))
    return {c: dict(skor=s, berita=b) for c, s, b in res}
