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
def fetch(code, now=None, days=14, kata="", batas=30):
    now = now or datetime.now(timezone.utc)
    u = "https://news.google.com/rss/search?q=" + urllib.parse.quote(f"{kata or 'saham'} {code} when:{days}d") + "&hl=id&gl=ID&ceid=ID:id"
    for i in range(3):
        try:
            r = requests.get(u, timeout=20, headers={"User-Agent": "Mozilla/5.0"}); r.raise_for_status(); akar = ET.fromstring(r.content); break
        except Exception: time.sleep(2+5*i)      # termasuk saat Google membalas halaman yang bukan RSS
    else: return code, None, []
    out = []
    for it in akar.iter("item"):
        t = it.findtext("title") or ""
        if not re.search(rf"\b{code}\b", t) or re.search(r"Milik Siapa|Kapitalisasi Pasar|BVB:", t): continue   # buang judul SEO
        d = parsedate_to_datetime(it.findtext("pubDate")); age = (now-d).total_seconds()/86400
        if 0 <= age <= days: out.append(dict(judul=t, tanggal=d.strftime("%Y-%m-%d"), url=it.findtext("link"), skor=score_title(t), umur=age))
    out.sort(key=lambda x: x["umur"])
    w = [math.exp(-x["umur"]/5) for x in out]
    s = sum(a*x["skor"] for a, x in zip(w, out))/(sum(w)+1.5) if out else 0.0     # +1.5: sedikit berita -> ditarik ke netral
    return code, s, out[:batas]
def fetch_all(codes, workers=4):
    with ThreadPoolExecutor(workers) as ex: res = list(ex.map(fetch, codes))
    return {c: dict(skor=s, berita=b) for c, s, b in res}

# ---------- KATALIS OTOMATIS: kejadian perusahaan yang terbaca dari judul berita. Ditampilkan di situs, TIDAK ikut skor. ----------
JENIS = [(n, a, re.compile(p, re.I)) for n, a, p in [      # urutan = prioritas bila satu judul cocok dengan beberapa pola
    ("Buyback dihentikan", -1, r"(henti|setop|\bstop)\w*[^,]*buyback|buyback[^,]*(dihenti|disetop)"),
    ("Penerbitan saham baru", -1, r"rights? issue|private placement|hmetd"),
    ("Sanksi atau perkara hukum", -1, r"sanksi|didenda|\bdenda\b|gugat|pkpu|tersangka|suspensi|disuspen"),
    ("Rugi menyusut", 1, r"\brugi[^,]*(susut|menyusut|turun|berkurang|mengecil)|(pangkas|balikkan) rugi|berbalik (untung|laba)"),
    ("Target usaha dipangkas", -1, r"(target|proyeksi)[^,]*(dipangkas|diturunkan)|pangkas (target|proyeksi)"),
    ("Laba turun atau rugi", -1, r"\b(me)?rugi\b|laba[^,]*(turun|anjlok|merosot|menyusut|tergerus|susut|melemah)"),
    ("Akuisisi atau merger", 1, r"akuisisi|\bmerger|caplok"),
    ("Kontrak baru", 1, r"(raih|kantongi|dapat|teken|menang|genggam)\w*[^,]*kontrak|kontrak (baru|jumbo|rp|us)"),
    ("Buyback", 1, r"buyback|pembelian kembali saham"),
    ("Dividen", 1, r"(tebar|bagi|guyur|siapkan|sebar|umumkan)\w*[^,]*dividen|dividen interim"),
    ("Laba naik", 1, r"laba[^,]*(naik|melonjak|tumbuh|melesat|meroket|lompat|melambung|terbang|menguat)"),
    ("Ekspansi atau target usaha", 1, r"ekspansi|capex|belanja modal|pabrik baru|gerai baru|tambah kapasitas|(bidik|target\w*)[^,]*(produksi|penjualan|pendapatan|laba|volume)")]]
BUANG = re.compile(r"rekomendasi|target harga|\bihsg\b|teknikal|top (gainers|losers)|saham (hari ini|pilihan)|pilihan|sekuritas|analis|speculative|harga saham|ditutup|dibuka|profil|terima dividen|dividen dari|akhiri|rampung|rumor|bantah|cek |adu |kaleidoskop|market cap|harga emas|ganti rugi|belum|tunda|klarifikasi|dicecar|kantongi dividen|kantongi[^,]*dividen interim", re.I)
BUKAN_KODE = set("IHSG BUMN BUMD RUPS PNBP RKAB MSCI FTSE UMKM ESDM HPAL OJOL PLTA PLTM PLTU PLTS CEPA MOPS LQ45 IDX30 IDX80 JATI BUMA NASA BATU EBIT ARPU HBA TAHU YANG".split())
KEJADIAN = "(laba OR dividen OR buyback OR akuisisi OR merger OR kontrak OR ekspansi OR capex OR target OR rights OR sanksi)"
def lengkapi(nw, codes, days=45):
    """Cari kejadian perusahaan sampai 45 hari ke belakang untuk saham yang lolos ke screener."""
    for c in codes: nw.setdefault(c, dict(skor=None, berita=[]))["lama"] = fetch(c, days=days, kata=KEJADIAN, batas=100)[2]; time.sleep(.4)
    return nw
def katalis_auto(nw, codes, n=3):
    out = []
    for c in codes:
        d = nw.get(c) or {}; ada, L = set(), []
        for b in d.get("berita", [])+d.get("lama", []):
            t = b["judul"].rsplit(" - ", 1)[0]; k = re.sub(r"\W+", "", t.lower())[:45]
            if k in ada or BUANG.search(t) or set(re.findall(r"\b[A-Z]{4}\b", t))-BUKAN_KODE-{c}: continue      # judul gabungan beberapa emiten dilewati
            ada.add(k); j = next(((a, r) for a, r, p in JENIS if p.search(t)), None)
            if j: L.append((j[0], j[1], b))
        g = {}
        for a, r, b in L: g.setdefault((a, r), []).append(b)
        for (a, r), x in sorted(g.items(), key=lambda q: -sum(math.exp(-y["umur"]/15) for y in q[1]))[:n]:      # paling banyak dan paling baru diberitakan
            y = min(x, key=lambda q: q["umur"]); out.append(dict(kode=c, jenis=a, arah="Positif" if r > 0 else "Negatif", judul=y["judul"], tanggal=y["tanggal"], url=y["url"], jumlah=len(x)))
    return out
