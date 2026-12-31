"""Model rekomendasi per jangka waktu (1, 3, 6 bulan): bobot faktor, target, dan stop disetel terpisah.
Penyetelan walk-forward: model tahun Y hanya belajar dari data sebelum Y, lalu dinilai pada tahun Y."""
import numpy as np, pandas as pd
from scipy.stats import norm
import engine as E
from universe import LQ45
HZ = {20: "1 bulan", 60: "3 bulan", 120: "6 bulan"}
# jarak target & stop dalam satuan ATR harian x akar(jumlah hari); lihat grid di uji_jarak()
JARAK = {20: (.8, .8), 60: (.8, .6), 120: (.8, .6)}       # (target, stop)
BIAYA = .006; TOP = 5
ARAH = {"beta": -1, "vol60": -1, "value": -1}      # arah yang dimaksud label; faktor lain +1
LABEL = {"mom12": "Momentum 12 bulan", "mom6": "Momentum 6 bulan", "hi52": "Dekat puncak 52 minggu", "ma200": "Di atas MA200", "ret20": "Imbal hasil 20 hari", "ret5": "Imbal hasil 5 hari",
         "macdh": "MACD", "alphaT": "Alpha terhadap IHSG", "beta": "Beta rendah", "vol60": "Volatilitas rendah", "cmf": "Aliran uang (CMF)", "obv": "OBV", "vwap": "Di atas VWAP 20 hari", "relvol": "Volume meningkat", "value": "Belum terlalu ramai ditransaksikan"}

def factors(p, B, F):
    A = p["adj"]; liq = (F["value"] >= 2) & B["beta"].notna() & (p["close"] >= 100) & F["mom6"].notna()
    Z = {"mom12": A.shift(20)/A.shift(250)-1, "mom6": F["mom6"], "hi52": F["hi52"], "ma200": F["ma200"], "ret20": F["ret20"], "ret5": F["ret5"], "macdh": F["macdh"], "alphaT": B["alphaT"], "beta": B["beta"],
         "vol60": B["r"].rolling(60).std(), "cmf": F["cmf"], "obv": F["obv"], "vwap": F["vwap"], "relvol": F["relvol"], "value": F["value"]}
    return {k: E.rank_z(v, liq).fillna(0).where(liq) for k, v in Z.items()}, liq

def ridge(x, y): return np.linalg.solve(x.T@x+.5*len(y)*np.eye(x.shape[1]), x.T@y)

def train(p, B, F, score):
    """Kembalikan: bobot terbaru, skor walk-forward, dan ringkasan akurasi lama vs setelah disetel."""
    Z, liq = factors(p, B, F); A, ix = p["adj"], p["ix"]; T = list(A); names = list(Z); L1 = np.array([t[:-3] in LQ45 for t in T])
    old = E.quant_score(E.pillars(p, B, F, liq, score)); days = np.arange(260, len(ix), 5); out = {}
    cube = np.stack([Z[k].values[days] for k in names], -1); yr = ix[days].year
    for H in HZ:
        fwd = (A.shift(-H-1)/A.shift(-1)-1); Y = E.rank_z(fwd, liq & fwd.notna()).values[days]; fv = fwd.values[days]; new = np.full(Y.shape, np.nan); g = ~np.isnan(cube[..., 0])
        for y in range(2019, ix[-1].year+1):
            s = np.argmax(ix.year == y); tr = g & ~np.isnan(Y) & (days < s-H-2)[:, None]; te = g & (yr == y)[:, None]
            new[te] = cube[te]@ridge(cube[tr], Y[tr])
        full = g & ~np.isnan(Y); w = ridge(cube[full], Y[full]); acc = []
        for lay, sel in (("LQ45", L1), ("Layer 2", ~L1)):
            for nm, S in (("Aturan awal", old.values[days]), ("Setelah disetel", new)):
                ic, ex, win, yy = [], [], [], []
                for i in range(len(days)):
                    ok = sel & ~np.isnan(new[i]) & ~np.isnan(Y[i]) & ~np.isnan(S[i])
                    if ok.sum() < 15: continue
                    ic.append(pd.Series(S[i][ok]).corr(pd.Series(Y[i][ok]), method="spearman")); f = np.minimum(fv[i][ok], .5); t = np.argsort(-S[i][ok])[:TOP]
                    ex.append(f[t].mean()-f.mean()); win.append((f[t] > f.mean()).mean()); yy.append(yr[i])
                ic = np.array(ic); acc.append(dict(horizon=HZ[H], hari=H, layer=lay, versi=nm, ic=ic.mean(), t=ic.mean()/ic.std()*np.sqrt(len(ic)*5/H), selisih=np.mean(ex)*100, menang=np.mean(win)*100, n=len(ic)))
        out[H] = dict(w=dict(zip(names, w)), new=new, acc=acc)
    return out, Z, liq, days

def simulate(raw, p, F, M, days, score):
    """Beli 5 teratas tiap layer di penutupan hari berikutnya, jual di target, stop, atau akhir periode. Gap menembus stop dijual di harga buka."""
    T, ix = list(p["adj"]), p["ix"]; g = lambda x: x[T].reindex(ix).values.astype(float); o, h, l, c = g(raw["Open"]), g(p["high"]), g(p["low"]), g(p["close"]); dv = np.nan_to_num(g(raw["Dividends"])); a = g(F["atr"]); L1 = np.array([t[:-3] in LQ45 for t in T]); rows = []
    for H, (kt, ks) in JARAK.items():
        for n, i in enumerate(days):
            if ix[i].year < 2019 or i+H+1 >= len(ix) or n % (1 if H == 20 else 2): continue
            for lay, sel in (("LQ45", L1), ("Layer 2", ~L1)):
                s = np.where(sel, M[H]["new"][n], np.nan); 
                if np.isfinite(s).sum() < 15: continue
                for j in np.argsort(-np.nan_to_num(s, nan=-9e9))[:TOP]:
                    e, d = c[i+1, j], a[i, j]*np.sqrt(H)
                    if not (e > 0 and d > 0): continue
                    st, tg, div, res, last = e*(1-ks*d), e*(1+kt*d), 0., None, e
                    for q in range(i+2, i+2+H):
                        if q >= len(ix) or np.isnan(c[q, j]): continue
                        div += dv[q, j]
                        if l[q, j] <= st: res = (min(o[q, j] if o[q, j] > 0 else st, st), "stop"); break
                        if h[q, j] >= tg: res = (max(tg, np.nan_to_num(o[q, j])), "target"); break
                        last = c[q, j]
                    x, how = res or (last, "waktu"); rows.append((H, lay, ix[i].year, E.regime_label(score.iloc[i]) if score.iloc[i] == score.iloc[i] else None, min((x+div)/e-1-BIAYA, 1), how))
    R = pd.DataFrame(rows, columns=["H", "layer", "tahun", "regime", "ret", "akhir"]); f = lambda x: dict(n=len(x), rata=x.ret.mean()*100, menang=(x.ret > 0).mean()*100, target=(x.akhir == "target").mean()*100, stop=(x.akhir == "stop").mean()*100, buruk=x.ret.quantile(.05)*100)
    out = []
    for H in HZ:
        for lay in ("LQ45", "Layer 2"):
            q = R[(R.H == H) & (R.layer == lay)]
            for rg in ("Semua", "Defensif", "Netral", "Ofensif"): out.append(dict(horizon=HZ[H], hari=H, layer=lay, regime=rg, **f(q if rg == "Semua" else q[q.regime == rg])))
    yr = [dict(horizon=HZ[H], hari=H, tahun=int(y), rata=float(x.ret.mean()*100), menang=float((x.ret > 0).mean()*100)) for (H, y), x in R.groupby(["H", "tahun"])]
    return out, yr

def catalyst_h(K, H):
    """Efek katalis untuk horizon H (asumsi, belum teruji historis)."""
    if not len(K): return pd.Series(dtype=float), {}
    def w(k):
        if k.tipe == "kejutan": return np.exp(-max(k.umur-1, 0)/20)
        if k.tipe == "tema": return {20: .35, 60: .6, 120: .8}[H]
        pos = k.dampak > 0
        if k.hari < 0: return 0.
        if k.hari < 3: return 0. if pos else .3
        return (.6 if pos else 1.) if k.hari <= H else .5*H/k.hari
    v = K.apply(lambda k: k.peluang/100*k.dampak*w(k)*(1-k.priced/100), axis=1); return v.groupby(K.kode).sum(), v

def recommend(raw, info, R, K, reg, ex, M, Z, sim, tick, n=4):
    p, B, F, sc = ex["p"], ex["B"], ex["F"], ex["score"]; m = p["ihsg"]; rows, ihsg = [], []
    for H, (kt, ks) in JARAK.items():
        old = E.HORIZON; E.HORIZON = H
        try: st = E.regime_stats(sc, m)
        finally: E.HORIZON = old
        g = st.loc[reg["label"]]; sm = m.pct_change().tail(120).std()*np.sqrt(H); e_m = float(g.e)
        ihsg.append(dict(horizon=HZ[H], hari=H, mid=float(m.iloc[-1]*(1+e_m)), lo=float(m.iloc[-1]*(1+e_m-1.28*sm)), hi=float(m.iloc[-1]*(1+e_m+1.28*sm)), p_naik=float(g.p)*100, e=e_m*100))
        ks_h, _ = catalyst_h(K, H); w = M[H]["w"]; con = pd.DataFrame({k: Z[k].iloc[-1]*w[k] for k in w}); raws = con.sum(axis=1, min_count=1)
        for lay in ("LQ45", "Layer 2"):
            ic = max(next(a["ic"] for a in M[H]["acc"] if a["layer"] == lay and a["versi"] == "Setelah disetel"), 0)
            d = R[R.layer == lay].copy(); t = d.index+".JK"; s = pd.Series(raws.reindex(t).values, d.index); z = pd.Series(norm.ppf((s.rank()-.5)/s.count()), d.index)
            idio = pd.Series(B["idio"].iloc[-1].reindex(t).values, d.index)*np.sqrt(H)*100; cat = ks_h.reindex(d.index).fillna(0)
            d["skor_h"] = .90*z+.10*(cat/(.25*idio)).clip(-2, 2); d["z"], d["cat"] = z, cat
            d["e"] = d.beta_val*e_m*100+ic/2*idio*z+.3*cat
            shock = set(K[(K.tipe == "kejutan") & (K.dampak < 0) & (K.priced < 75) & (K.umur <= 20)].kode) if len(K) else set()      # kabar buruk baru yang dampaknya belum jelas: tunda
            ok = ~d.index.isin(shock) & (d["e"] > 0) & (z > 0) & (cat > -.15*idio) & (d.value >= 3) & (d.per > 0) & (d.returnOnEquity > 0) & ~(d.earningsGrowth < -30)
            hr = next(x for x in sim if x["hari"] == H and x["layer"] == lay and x["regime"] == reg["label"])
            sec = {}; k = 0
            for c, q in d[ok].sort_values("skor_h", ascending=False).iterrows():
                if sec.get(q.sektor, 0) >= 2 or k >= n: continue
                sec[q.sektor] = sec.get(q.sektor, 0)+1; k += 1; dist = q.atr*np.sqrt(H); tg, stp = tick(q.close*(1+kt*dist)), tick(q.close*(1-ks*dist))
                cv = con.loc[c+".JK"]; top = cv[[i for i in cv.index if w[i]*ARAH.get(i, 1) > 0]].sort_values(ascending=False).head(3); rows.append(dict(id=f"{H}-{c}", horizon=HZ[H], hari=H, layer=lay, urut=k, kode=c, nama=q.nama, sektor=q.sektor, harga=float(q.close), target=tg, stop=stp, naik=(tg/q.close-1)*100, turun=(stp/q.close-1)*100,
                    rr=(tg-q.close)/(q.close-stp), skor=float(norm.cdf(q.skor_h/.9)*100), perkiraan=float(q["e"]), katalis=float(q["cat"]), porsi=min(100/abs((stp/q.close-1)*100), 20.), p_target=hr["target"], p_stop=hr["stop"], rata=hr["rata"], menang=hr["menang"], buruk=hr["buruk"], alasan=", ".join(LABEL[i] for i in top.index if top[i] > 0)))
    return rows, ihsg
