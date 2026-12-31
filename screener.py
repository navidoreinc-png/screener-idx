"""Screener IDX dua layer. Jalankan:  python screener.py
Keluaran: output/hasil_screener.xlsx, output/result.json"""
import json, os, sys, glob, time, warnings
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd
from scipy.stats import norm
from universe import LQ45, CANDIDATES, MACRO, LQ45_SAMPAI
import engine as E
warnings.filterwarnings("ignore")
OUT = "output"
CAP_MAX, VAL_MIN, PRICE_MIN = 20e12, 2.0, 100          # layer 2: < Rp20 T, transaksi median >= Rp2 M/hari, harga >= Rp100
EXPOSURE = {"Defensif": 30, "Netral": 60, "Ofensif": 100}   # porsi modal maksimum di saham (aturan sederhana, silakan ubah)
KAT = .3          # efek katalis disusutkan: uji tema Juni 2026 hanya cocok sekitar separuh
INFO = ['marketCap','sector','industry','trailingPE','forwardPE','returnOnEquity','earningsGrowth','revenueGrowth','targetMeanPrice','numberOfAnalystOpinions','longName']

def download():
    import yfinance as yf
    import catatan
    T = [t+".JK" for t in dict.fromkeys(LQ45+CANDIDATES+catatan.kode_terbuka())]; raw = None; sisa = T+list(MACRO.values())
    for k in range(4):                                       # Yahoo kadang menolak sebagian permintaan: ulangi yang gagal saja
        x = yf.download(sisa, start="2015-06-01", auto_adjust=False, actions=True, progress=False, threads=6)
        ok = [t for t in sisa if ("Close", t) in x and x["Close"][t].notna().any()]; x = x.loc[:, x.columns.get_level_values(1).isin(ok)]
        raw = x if raw is None else pd.concat([raw, x], axis=1); sisa = [t for t in sisa if t not in ok]
        if len(sisa) <= 15 and not set(sisa) & set(MACRO.values()): break
        time.sleep(45*(k+1))
    raw = raw.sort_index()
    def f(t):
        for i in range(3):
            try: x = yf.Ticker(t).info; return t, {k: x.get(k) for k in INFO}
            except Exception: time.sleep(2+3*i)
        return t, {}
    with ThreadPoolExecutor(5) as ex: info = dict(ex.map(f, T))
    old = json.load(open("data/info.json")) if os.path.exists("data/info.json") else {}      # cadangan bila Yahoo menolak permintaan
    info = {t: (v if v.get("marketCap") else old.get(t, v)) for t, v in info.items()}
    os.makedirs("data", exist_ok=True); json.dump(info, open("data/info.json", "w")); return raw, info

def drop_partial(raw, now=None):
    """Buang bar hari ini bila bursa belum tutup (sebelum 16.30 WIB), supaya sinyal memakai harga penutupan."""
    now = now or pd.Timestamp.now(tz="Asia/Jakarta")
    cut = now.normalize().tz_localize(None)
    return raw[raw.index < cut] if now.hour*60+now.minute < 16*60+30 else raw[raw.index <= cut]

def periksa(raw):
    """Hentikan sebelum situs ditimpa kalau datanya rusak atau tidak lengkap."""
    m = raw["Close"]["^JKSE"].dropna() if ("Close", "^JKSE") in raw else pd.Series(dtype=float); lost = [k for k, t in MACRO.items() if ("Close", t) not in raw]
    if not len(m) or lost: raise SystemExit(f"Data indeks/makro tidak lengkap: {lost or 'IHSG'}. Situs lama dibiarkan.")
    T = [t+".JK" for t in LQ45 if ("Close", t+".JK") in raw]; n = int(raw["Close"][T].loc[m.index[-1]].notna().sum())
    if n < 40: raise SystemExit(f"Hanya {n} dari 45 saham LQ45 punya harga {m.index[-1].date()}. Situs lama dibiarkan.")
    print(f"Data sampai {m.index[-1].date()}, {n}/45 LQ45 lengkap")

def tick(x):
    s = 1 if x < 200 else 2 if x < 500 else 5 if x < 2000 else 10 if x < 5000 else 25
    return float(round(x/s)*s)

# ---------- KATALIS: buy the rumour, sell the news ----------
def catalyst_table(cat, p, B):
    ix, adj, m = p["ix"], p["adj"], p["ihsg"]; now = ix[-1]; rows = []
    for _, c in cat.iterrows():
        t0 = pd.Timestamp(c.mulai); i0 = max(ix.searchsorted(t0)-1, 0); age = len(ix)-1-i0
        ev = pd.Timestamp(c.tanggal_event) if isinstance(c.tanggal_event, str) and c.tanggal_event else None
        d = int(np.busday_count(now.date(), ev.date())) if ev is not None else None
        for code in c.saham.split():
            t = code+".JK"
            if t not in adj: continue
            b = B["beta"][t].iloc[-1]; b = 1.0 if b != b else b
            car = (adj[t].iloc[-1]/adj[t].iloc[i0]-1) - b*(m.iloc[-1]/m.iloc[i0]-1)      # gerak abnormal sejak rumor mulai
            priced = float(np.clip(car*100/(c.arah*c.dampak_pct), -.25, 1.3)); sisa = 1-priced
            if c.tipe == "kejutan": w, fase = np.exp(-max(age-1, 0)/10), "Kejutan: harga masih menyesuaikan"
            elif c.tipe == "tema": w, fase = .35, "Tema berjalan"
            elif d > 60: w, fase = .15, "Masih jauh"
            elif d > 20: w, fase = .5, "Rumor awal" if c.arah > 0 else "Antisipasi negatif"
            elif d >= 3: w, fase = 1.0, "Fase rumor" if c.arah > 0 else "Antisipasi negatif"
            elif d >= 0: w, fase = .3, "Menjelang berita: kurangi posisi" if c.arah > 0 else "Menjelang berlaku"
            else: w, fase = -.25*np.exp(d/10), "Berita sudah keluar: jual saat ramai" if c.arah > 0 else "Sudah berlaku"
            if priced > .75 and w > 0: fase = "Sebagian besar sudah di-price in"
            k = c.arah*c.peluang*c.dampak_pct*w*(sisa if w > 0 else 1)
            if d is not None and d < -20 or c.tipe == "kejutan" and age > 60 or c.tipe == "tema" and age > 120: continue      # katalis kedaluwarsa
            rows.append(dict(umur=age, kode=code, judul=c.judul, arah="Positif" if c.arah > 0 else "Negatif", tipe=c.tipe, event=c.tanggal_event if ev is not None else "",
                hari=d, peluang=c.peluang*100, dampak=c.arah*c.dampak_pct, gerak=car*100, priced=priced*100, fase=fase, kontribusi=k, sumber=c.sumber, catatan=c.catatan))
    return pd.DataFrame(rows)

# ---------- ORDER FLOW: Ringkasan Saham BEI (opsional) ----------
def idx_flow(folder="idx_summary"):
    """Taruh unduhan 'Ringkasan Saham' BEI (xlsx) di folder idx_summary/. Menghitung aliran asing dan antrean bid/offer."""
    fr = []
    for f in sorted(glob.glob(f"{folder}/*.xlsx"))[-20:]:
        d = pd.read_excel(f); d.columns = [str(c).strip().lower() for c in d.columns]
        need = {"kode saham", "volume", "foreign buy", "foreign sell", "bid volume", "offer volume"}
        if need - set(d.columns): print("Dilewati, kolom tidak lengkap:", f); continue
        fr.append(d.set_index("kode saham")[list(need-{"kode saham"})].apply(pd.to_numeric, errors="coerce"))
    if not fr: return None
    s = pd.concat(fr).groupby(level=0).sum()
    last = fr[-1]
    return pd.DataFrame({"asing": (s["foreign buy"]-s["foreign sell"])/s["volume"].replace(0, np.nan),
                         "antrean": (last["bid volume"]-last["offer volume"])/(last["bid volume"]+last["offer volume"]).replace(0, np.nan)})

def run(raw, info, news, cat, calib, flow=None):
    T = [t+".JK" for t in LQ45+CANDIDATES if t+".JK" in raw["Adj Close"] and raw["Adj Close"][t+".JK"].notna().sum() > 150]
    p = E.panel(raw, T); B = E.beta_block(p); F = E.features(p, B); X = E.regime_features(raw, p); sc, S = E.regime_score(X)
    m = p["ihsg"]; stat = E.regime_stats(sc, m); lab = E.regime_label(sc.iloc[-1]); rg = stat.loc[lab]
    sm20 = m.pct_change().tail(60).std()*np.sqrt(20); e_m = float(rg.e)
    last = p["close"].iloc[-1]; cap = pd.Series({t: (info.get(t) or {}).get("marketCap") for t in T}, dtype=float)
    traded = p["vol"].tail(5).sum() > 0
    ok = traded & F["value"].iloc[-1].notna() & B["beta"].iloc[-1].notna()
    L1 = [t for t in T if t[:-3] in LQ45 and ok[t]]
    L2 = [t for t in T if t[:-3] not in LQ45 and ok[t] and cap[t] < CAP_MAX and F["value"][t].iloc[-1] >= VAL_MIN and last[t] >= PRICE_MIN]
    K = catalyst_table(cat, p, B); ks = K.groupby("kode").kontribusi.sum() if len(K) else pd.Series(dtype=float)
    out = []
    for name, names in (("LQ45", L1), ("Layer 2", L2)):
        mask = pd.DataFrame(False, index=p["ix"], columns=T); mask.loc[:, names] = True
        P = {k: v.iloc[-1] for k, v in E.pillars(p, B, F, mask, sc).items()}
        d = pd.DataFrame({k: P[k][names] for k in P}); ic = max(calib.get(name, 0.0), 0.0)
        code = [t[:-3] for t in names]
        if flow is not None:                                      # data asing/antrean asli menggantikan 50% pilar volume
            z = lambda s: pd.Series(norm.ppf((s.rank()-.5)/s.count()), index=s.index)
            fl = flow.reindex(code); fz = (z(fl.asing).fillna(0)*.7+z(fl.antrean).fillna(0)*.3); fz.index = names; d["volume"] = .5*d.volume+.5*fz
        d["katalis"] = [ks.get(c, 0.0) for c in code]; d["berita"] = [(news.get(c) or {}).get("skor") or 0.0 for c in code]
        d["sentimen"] = (d.katalis/1.5).clip(-2.5, 2.5)      # nada judul berita tidak dipakai: terbukti tidak meramalkan harga
        g = lambda k: pd.Series({t: (info.get(t) or {}).get(k) for t in names}, dtype=float)
        ups = g("targetMeanPrice")/last[names]-1; ups = ups.where(g("numberOfAnalystOpinions") >= 3)
        zr = lambda s: pd.Series(norm.ppf((s.rank()-.5)/max(s.count(), 1)), index=s.index).fillna(-.3)
        per = g("trailingPE")
        d["potensi"] = (zr(g("earningsGrowth").clip(-1, 2))+zr(g("revenueGrowth").clip(-1, 1))+zr(g("returnOnEquity").clip(-.5, .6))+zr(-per.where(per > 0)))/4
        q = sum(d[k].fillna(0)*E.W[k] for k in ("beta", "teknikal", "volume"))/(1-E.W["sentimen"]); qz = (q-q.mean())/q.std()
        comp = sum(d[k].fillna(0)*E.W[k] for k in E.W)
        if name == "Layer 2": comp = .85*comp+.15*d.potensi*1.5
        d["skor"] = norm.cdf(comp/.8)*100
        idio = B["idio"].iloc[-1][names]*np.sqrt(20); beta = B["beta"].iloc[-1][names]
        d["e_alpha"] = (ic*idio*qz)*100 + KAT*d.katalis
        d["e_total"] = beta*e_m*100 + d.e_alpha; sd = np.sqrt((beta*sm20)**2+idio**2)*100
        d["lo"], d["hi"] = d.e_total-1.28*sd, d.e_total+1.28*sd
        d["p_naik"], d["p_outperform"] = norm.cdf(d.e_total/sd)*100, norm.cdf(d.e_alpha/(idio*100))*100
        d["layer"], d["beta_val"], d["beta_up"], d["beta_dn"] = name, beta, B["beta_up"].iloc[-1][names], B["beta_dn"].iloc[-1][names]
        for k in ("rsi", "ma20", "ma50", "ma200", "hi52", "ret5", "ret20", "relvol", "cmf", "obv", "atr", "value", "sup", "res"): d[k] = F[k].iloc[-1][names]
        d["close"], d["cap"], d["upside"] = last[names], cap[names]/1e12, ups*100
        for k in ("earningsGrowth", "revenueGrowth", "returnOnEquity"): d[k] = g(k)*100
        d["per"] = per; d["sektor"] = [(info.get(t) or {}).get("sector") or "Lain" for t in names]; d["nama"] = [(info.get(t) or {}).get("longName") or t for t in names]
        d.index = code; out.append(d)
    R = pd.concat(out)
    def sig(x):
        if x.skor >= 70 and x.e_alpha > 0 and (x.ma50 > 0 or x.ma20 > 0): return "Kandidat utama"
        if x.skor >= 60 and x.e_alpha > 0: return "Pantau"
        if x.skor <= 30: return "Hindari"
        if x.katalis <= -1: return "Tunggu"          # chart boleh bagus, tetapi katalis negatif belum selesai
        return "Netral"
    R["sinyal"] = R.apply(sig, axis=1)
    R["stop"] = [tick(c*(1-.8*a*np.sqrt(20))) for c, a in zip(R.close, R.atr)]      # jarak 1 bulan, sama dengan halaman Rekomendasi
    R["target"] = [tick(c*(1+.8*a*np.sqrt(20))) for c, a in zip(R.close, R.atr)]
    R = R.sort_values(["layer", "skor"], ascending=[False, False]); R = pd.concat([R[R.layer == "LQ45"], R[R.layer != "LQ45"]]); R["rank"] = R.groupby("layer").cumcount()+1
    reg = dict(tanggal=str(p["ix"][-1].date()), ihsg=float(m.iloc[-1]), skor=int(sc.iloc[-1]), label=lab, p_naik=float(rg.p)*100, e=e_m*100,
        lo=float(m.iloc[-1]*(1+e_m-1.28*sm20)), hi=float(m.iloc[-1]*(1+e_m+1.28*sm20)), mid=float(m.iloc[-1]*(1+e_m)), eksposur=EXPOSURE[lab],
        checks=[dict(syarat=E.CHECKS[k], lolos=int(S[k].iloc[-1]), nilai=float(X[k].iloc[-1])) for k in E.CHECKS], stat=stat.reset_index().rename(columns={"index": "label"}).to_dict("records"))
    return R, K, reg, dict(p=p, B=B, F=F, score=sc, X=X)

def save_xlsx(R, K, reg, bt, path, rec=None, acc=None):
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.formatting.rule import ColorScaleRule
    from openpyxl.utils import get_column_letter
    cols = {"rank":"Peringkat","nama":"Nama","sektor":"Sektor","sinyal":"Sinyal","skor":"Skor 0-100","close":"Harga","e_total":"Prediksi 20 hari %","lo":"Batas bawah 80% %","hi":"Batas atas 80% %","p_naik":"Peluang naik %","p_outperform":"Peluang ungguli IHSG %",
        "beta_val":"Beta","beta_up":"Beta saat IHSG naik","beta_dn":"Beta saat IHSG turun","sentimen":"Skor sentimen","teknikal":"Skor teknikal","volume":"Skor volume","beta":"Skor beta & alpha","rsi":"RSI","sup":"Support 20H","res":"Resistance 20H","stop":"Stop 1 bulan","target":"Target 1 bulan","value":"Transaksi Rp M/hari","cap":"Market cap Rp T","potensi":"Skor potensi"}
    with pd.ExcelWriter(path, engine="openpyxl") as w:
        pd.DataFrame([("Tanggal data", reg["tanggal"]), ("IHSG", round(reg["ihsg"], 2)), ("Regime", reg["label"]), ("Skor regime (0-5)", reg["skor"]), ("Peluang IHSG naik 20 hari %", round(reg["p_naik"], 1)), ("Rentang 80% bawah", round(reg["lo"])), ("Rentang 80% atas", round(reg["hi"])), ("Porsi saham maksimum %", reg["eksposur"])]+[(c["syarat"], "Ya" if c["lolos"] else "Tidak") for c in reg["checks"]], columns=["Item", "Nilai"]).to_excel(w, sheet_name="Arah IHSG", index=False)
        if rec: pd.DataFrame(rec)[["horizon", "layer", "urut", "kode", "nama", "harga", "target", "naik", "stop", "turun", "rr", "perkiraan", "p_target", "p_stop", "rata", "porsi", "alasan"]].round(2).set_axis(["Jangka waktu", "Layer", "Urutan", "Kode", "Nama", "Harga acuan", "Target", "Target %", "Stop loss", "Stop %", "Untung : rugi", "Perkiraan model %", "Historis kena target %", "Historis kena stop %", "Rata-rata hasil historis %", "Porsi maks % modal (risiko 1%)", "Alasan utama"], axis=1).to_excel(w, sheet_name="Rekomendasi", index=False)
        for lay in ("LQ45", "Layer 2"):
            d = R[R.layer == lay][list(cols)].rename(columns=cols); d.index.name = "Kode"; d.round(2).reset_index().to_excel(w, sheet_name=lay, index=False)
        K.sort_values("kontribusi", key=abs, ascending=False).round(2).to_excel(w, sheet_name="Katalis", index=False)
        if bt:
            pd.DataFrame(bt["robust"]).round(2).rename(columns={"n": "Jumlah periode uji", "selisih": "Selisih vs rata-rata %/20 hari", "selisih_dipotong": "Selisih bila lonjakan >30% dipotong", "menang": "% pilihan yang menang", "periode_menang": "% periode yang menang", "layer": "Layer"}).to_excel(w, sheet_name="Uji sinyal", index=False)
            pd.DataFrame(bt["tahunan"]).round(2).to_excel(w, sheet_name="Uji per tahun", index=False)
            st = pd.DataFrame(bt["stats"]).round(2); st["catatan"] = "Terlalu bagus: universe berisi saham yang bertahan sampai hari ini, ditopang sedikit saham yang naik ekstrem. Pakai lembar Uji sinyal sebagai acuan."; st.to_excel(w, sheet_name="Simulasi portofolio", index=False)
        if acc: pd.DataFrame(acc).round(3).to_excel(w, sheet_name="Akurasi 10 tahun", index=False)
        for ws in w.book:
            ws.freeze_panes = "B2" if ws.title in ("LQ45", "Layer 2") else "A2"; ws.auto_filter.ref = ws.dimensions
            for c in ws[1]: c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="0B1F4B"); c.alignment = Alignment(wrap_text=True, vertical="center")
            for i, col in enumerate(ws.columns, 1): ws.column_dimensions[get_column_letter(i)].width = min(max(len(str(c.value or "")) for c in col[1:] or col)+2, 48) if ws.max_row > 1 else 14
            for i, c in enumerate(ws[1], 1): ws.column_dimensions[get_column_letter(i)].width = max(ws.column_dimensions[get_column_letter(i)].width, 11)
            if ws.title in ("LQ45", "Layer 2"):
                l = get_column_letter(list(cols).index("skor")+2); ws.conditional_formatting.add(f"{l}2:{l}{ws.max_row}", ColorScaleRule(start_type="num", start_value=0, start_color="F4B6B6", mid_type="num", mid_value=50, mid_color="FFFFFF", end_type="num", end_value=100, end_color="A9D8B8"))

def main():
    os.makedirs(OUT, exist_ok=True); import news as N
    print("1/5 Mengunduh harga dan fundamental..."); raw, info = download(); raw = drop_partial(raw); periksa(raw)
    import backtest
    print("2/5 Menguji ulang aturan pada data historis..."); bt = backtest.run(raw); json.dump(bt, open(f"{OUT}/backtest.json", "w"))
    print("3/5 Membaca berita..."); nw = N.fetch_all([t for t in LQ45+CANDIDATES if t in LQ45 or ((info.get(t+".JK") or {}).get("marketCap") or 9e99) < CAP_MAX])
    R, K, reg, ex = run(raw, info, nw, pd.read_csv("catalysts.csv"), bt["calib"], idx_flow())
    nw = N.lengkapi(nw, R.index); auto = N.katalis_auto(nw, R.index); import horizon as H, situs
    print("4/5 Menyetel model 1, 3, dan 6 bulan..."); M, Z, _, days = H.train(ex["p"], ex["B"], ex["F"], ex["score"]); sim, yr = H.simulate(raw, ex["p"], ex["F"], M, days, ex["score"])
    rec, ih = H.recommend(raw, info, R, K, reg, ex, M, Z, sim, tick); acc = [a for h in M for a in M[h]["acc"]]
    print("5/5 Menyimpan..."); save_xlsx(R, K, reg, bt, f"{OUT}/hasil_screener.xlsx", rec, acc); import catatan, shutil; cat = catatan.perbarui(raw, rec, reg["tanggal"]); reg.update(dibuat=pd.Timestamp.now(tz="Asia/Jakarta").isoformat(timespec="minutes"), lq45_sampai=LQ45_SAMPAI, katalis_terbaru=str(pd.read_csv("catalysts.csv").mulai.max()))
    situs.export(raw, R, K, reg, ex, nw, bt, rec, ih, acc, sim, yr, cat, auto=auto); shutil.copy(f"{OUT}/hasil_screener.xlsx", "situs/hasil_screener.xlsx")
    print(pd.DataFrame(rec)[["horizon", "layer", "kode", "harga", "target", "stop"]].to_string(index=False))
    jml = K.groupby("kode").size().add(pd.Series([a["kode"] for a in auto], dtype=object).value_counts(), fill_value=0); print("Saham dengan katalis kurang dari 2:", [k for k in R.index if K.kode.eq(k).sum() < 2] or "tidak ada", "| setelah berita otomatis:", [k for k in R.index if jml.get(k, 0) < 2] or "tidak ada")
    json.dump(dict(regime=reg, saham=json.loads(R.reset_index(names="kode").to_json(orient="records")), katalis=json.loads(K.to_json(orient="records"))), open(f"{OUT}/result.json", "w"), ensure_ascii=False)
    print(f"\n{reg['tanggal']}  IHSG {reg['ihsg']:.0f}  regime {reg['label']} ({reg['skor']}/5), peluang naik {reg['p_naik']:.0f}%, porsi saham maks {reg['eksposur']}%")
    for lay in ("LQ45", "Layer 2"): print(f"\n{lay}\n", R[R.layer == lay].head(10)[["sinyal", "skor", "close", "e_total", "lo", "hi", "p_outperform", "beta_val", "stop", "target"]].round(1).to_string())
if __name__ == "__main__": main()
