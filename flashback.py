"""Flashback: putar waktu ke satu tanggal, jalankan seluruh model hanya dengan data sampai hari itu, lalu cocokkan dengan kejadian sebenarnya."""
import numpy as np, pandas as pd
import backtest, engine as E, horizon as H, screener as S
rng = np.random.default_rng(7)

def result(raw, code, i, h, kt, ks, atr, lv=None):
    """Beli di penutupan hari berikutnya; jual di target, stop, atau akhir periode. Hasil termasuk dividen, setelah biaya 0,6%."""
    t = code+".JK"; ix = raw["Close"][E.IDX].dropna().index; g = lambda k: raw[k][t].reindex(ix).values.astype(float); o, hi, lo, c, dv = g("Open"), g("High"), g("Low"), g("Close"), np.nan_to_num(g("Dividends"))
    e, d = c[i+1], atr*np.sqrt(h); st, tg = (c[i]*(1-ks*d), c[i]*(1+kt*d)) if lv is None else lv; div, last, end = 0., e, min(i+1+h, len(ix)-1)
    if not (e > 0 and d > 0): return None
    m = raw["Close"][E.IDX].reindex(ix).values; ih = lambda q: (m[q]/m[i+1]-1)*100
    for q in range(i+2, end+1):
        if np.isnan(c[q]): continue
        div += dv[q]
        if lo[q] <= st: x = min(o[q] if o[q] > 0 else st, st); return dict(masuk=e, keluar=x, akhir="Stop", tanggal=str(ix[q].date()), hasil=((x+div)/e-1-H.BIAYA)*100, ihsg=ih(q))
        if hi[q] >= tg: x = max(tg, np.nan_to_num(o[q])); return dict(masuk=e, keluar=x, akhir="Target", tanggal=str(ix[q].date()), hasil=((x+div)/e-1-H.BIAYA)*100, ihsg=ih(q))
        last = c[q]
    return dict(masuk=e, keluar=last, akhir="Akhir periode", tanggal=str(ix[end].date()), hasil=((last+div)/e-1-H.BIAYA)*100, ihsg=ih(end))

def run(raw, info, date, lq45, news, cat, n=4):
    past = raw[raw.index <= date].copy(); ix = raw["Close"][E.IDX].dropna().index; i = ix.searchsorted(pd.Timestamp(date), side="right")-1
    old = (S.LQ45, S.CANDIDATES, H.LQ45, backtest.LQ45, backtest.CANDIDATES); al = list(dict.fromkeys(old[0]+old[1]))
    S.LQ45 = H.LQ45 = backtest.LQ45 = lq45; S.CANDIDATES = backtest.CANDIDATES = [t for t in al if t not in lq45]
    try:
        bt = backtest.run(past); R, K, reg, ex = S.run(past, info, news, cat, bt["calib"]); M, Z, _, days = H.train(ex["p"], ex["B"], ex["F"], ex["score"]); sim, yr = H.simulate(past, ex["p"], ex["F"], M, days, ex["score"])
        rec, ih = H.recommend(past, info, R, K, reg, ex, M, Z, sim, S.tick, n)
    finally: S.LQ45, S.CANDIDATES, H.LQ45, backtest.LQ45, backtest.CANDIDATES = old
    m = raw["Close"][E.IDX].dropna(); out, ringkas, ihs = [], [], []
    for x in ih:
        h = x["hari"]; a = float(m.iloc[min(i+h, len(m)-1)]); ihs.append({**x, "nyata": a, "di_rentang": bool(x["lo"] <= a <= x["hi"]), "awal": float(m.iloc[i])})
        kt, ks = H.JARAK[h]; al = {l: [r for c in R[(R.layer == l) & (R.value >= 3)].index if (r := result(raw, c, i, h, kt, ks, R.atr[c]))] for l in ("LQ45", "Layer 2")}
        pick = [{**r, **result(raw, r["kode"], i, h, kt, ks, R.atr[r["kode"]], (r["stop"], r["target"]))} for r in rec if r["hari"] == h]; out += pick
        if not pick: continue
        k = {l: sum(r["layer"] == l for r in pick) for l in al}; v = {l: np.array([q["hasil"] for q in al[l]]) for l in al}
        acak = np.array([np.concatenate([rng.choice(v[l], k[l], replace=False) for l in al]).mean() for _ in range(10000)]); mean = np.mean([r["hasil"] for r in pick]); ih_ = np.mean([r["ihsg"] for r in pick])
        ringkas.append(dict(horizon=x["horizon"], hari=h, n=len(pick), menang=np.mean([r["hasil"] > 0 for r in pick])*100, ungguli=np.mean([r["hasil"] > r["ihsg"] for r in pick])*100, rata=mean, ihsg=ih_, acak=acak.mean(), menang_acak=np.mean(np.concatenate(list(v.values())) > 0)*100, persentil=(acak < mean).mean()*100,
            target=np.mean([r["akhir"] == "Target" for r in pick])*100, stop=np.mean([r["akhir"] == "Stop" for r in pick])*100))
    A = raw["Adj Close"]; nyata = {h: pd.Series({c: float(A[c+".JK"].dropna().iloc[lambda s: s.index.searchsorted(ix[min(i+h, len(ix)-1)], side="right")-1]/A[c+".JK"].loc[:ix[i]].dropna().iloc[-1]-1)*100 for c in R.index}) for h in H.HZ}
    return dict(R=R, K=K, reg=reg, rec=out, ringkas=ringkas, ihsg=ihs, nyata=nyata, M=M, i=i)

def banyak(raw, start="2019-01-01", n=4):
    """Ulangi flashback di setiap akhir bulan (tanpa sentimen). Model tiap tahun hanya belajar dari tahun-tahun sebelumnya."""
    from universe import LQ45, CANDIDATES
    T = [t+".JK" for t in LQ45+CANDIDATES if t+".JK" in raw["Adj Close"] and raw["Adj Close"][t+".JK"].notna().sum() > 150]
    p = E.panel(raw, T); B = E.beta_block(p); F = E.features(p, B); sc, _ = E.regime_score(E.regime_features(raw, p)); M, Z, liq, days = H.train(p, B, F, sc); ix = p["ix"]; atr = F["atr"]; val = F["value"]
    akhir = [ix[ix <= d][-1] for d in pd.date_range(start, ix[-1], freq="ME")]; rows = []
    for h, (kt, ks) in H.JARAK.items():
        for d in akhir:
            i = ix.get_loc(d); 
            if i+h+1 >= len(ix): continue
            j = np.searchsorted(days, i, side="right")-1; s = pd.Series(M[h]["new"][j], T); lay = []
            for l in ("LQ45", "Layer 2"):
                q = s[[t for t in T if (t[:-3] in LQ45) == (l == "LQ45") and s[t] == s[t] and val[t].iloc[i] >= 3]]
                res = {t: result(raw, t[:-3], i, h, kt, ks, atr[t].iloc[i]) for t in q.index}; res = {t: v for t, v in res.items() if v}
                top = [t for t in q.sort_values(ascending=False).index if t in res][:n]; lay.append((top, res))
            pk = [r[t] for top, r in lay for t in top]; al = np.mean([np.mean([v["hasil"] for v in r.values()]) for _, r in lay]); a = np.mean([v["hasil"] for v in pk])
            rows.append(dict(tanggal=str(d.date()), hari=h, horizon=H.HZ[h], regime=E.regime_label(sc.iloc[i]) if sc.iloc[i] == sc.iloc[i] else None, rata=a, menang=np.mean([v["hasil"] > 0 for v in pk])*100, ihsg=np.mean([v["ihsg"] for v in pk]), semua=al, menang_semua=np.mean([v["hasil"] > 0 for _, r in lay for v in r.values()])*100))
    return pd.DataFrame(rows)
