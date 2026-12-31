"""Uji historis aturan kuantitatif (beta, teknikal, volume). Sentimen TIDAK ikut diuji karena arsip katalis historis tidak tersedia."""
import numpy as np, pandas as pd
from universe import LQ45, CANDIDATES
import engine as E
H = E.HORIZON; TOP = 8
COST = {"LQ45": .004+.004, "Layer 2": .004+.010}     # komisi+pajak bolak-balik + selisih bid/offer
EXP = {"Defensif": .3, "Netral": .6, "Ofensif": 1.0}

def run(raw):
    T = [t+".JK" for t in LQ45+CANDIDATES if t+".JK" in raw["Adj Close"] and raw["Adj Close"][t+".JK"].notna().sum() > 150]
    p = E.panel(raw, T); B = E.beta_block(p); F = E.features(p, B); X = E.regime_features(raw, p); sc, _ = E.regime_score(X); m, adj, ix = p["ihsg"], p["adj"], p["ix"]
    fm = m.shift(-H)/m-1; fr = (adj.shift(-H)/adj-1).clip(-.7, 1.5); ex = fr.sub(fm, axis=0)
    liq = (F["value"] >= 2) & B["beta"].notna() & (p["close"] >= 100)
    start = ix.searchsorted(pd.Timestamp("2016-07-01")); out = dict(stats=[], ic=[], beta=[], calib={}, curve=[], tahunan=[], robust=[]); curves = {}
    for name, names in (("LQ45", LQ45), ("Layer 2", CANDIDATES)):
        mk = liq.copy(); mk.loc[:, [t for t in T if t[:-3] not in names]] = False
        P = E.pillars(p, B, F, mk, sc); P["gabungan"] = E.quant_score(P)
        def ic(z, sel=None):
            d = z.iloc[start::5]; d = d if sel is None else d[sel.reindex(d.index).fillna(False).astype(bool)]
            s = d.corrwith(ex.loc[d.index], axis=1, method="spearman").dropna(); return s.mean(), s.mean()/s.std()*np.sqrt(len(s)*5/H), len(s)
        for k, z in P.items():
            a = ic(z); h1 = ic(z, pd.Series(z.index < "2024", index=z.index)); h2 = ic(z, pd.Series(z.index >= "2024", index=z.index))
            out["ic"].append(dict(layer=name, pilar=k, ic=a[0], t=a[1], ic_2016_23=h1[0], ic_2024_26=h2[0]))
        out["calib"][name] = max(ic(P["gabungan"])[0], 0)/2                 # dibelah dua: hasil masa lalu hampir selalu lebih bagus dari masa depan
        bz = E.rank_z(B["beta"], mk).rank(axis=1, pct=True); d = slice(start, None, 5)
        for cond, c in (("IHSG naik", fm > 0), ("IHSG turun", fm <= 0)):
            c = c & fm.notna(); out["beta"].append(dict(layer=name, kondisi=cond, beta_tinggi=ex.where(bz > .8).mean(axis=1)[c].iloc[d].mean()*100, beta_rendah=ex.where(bz <= .2).mean(axis=1)[c].iloc[d].mean()*100))
        # uji kejujuran: seberapa sering pilihan menang, dan berapa sisa keunggulan bila lonjakan >30% per saham dipotong
        ent = (adj.shift(-H-1)/adj.shift(-1)-1); rows = []
        for i in range(start, len(ix)-H-1, 5):
            g = P["gabungan"].iloc[i].dropna()
            if len(g) < TOP*2: continue
            u = ent.loc[ix[i], g.index].dropna(); s = ent.loc[ix[i], g.nlargest(TOP).index].dropna(); uc, scp = u.clip(upper=.3), s.clip(upper=.3)
            rows.append((ix[i].year, s.mean()-u.mean(), scp.mean()-uc.mean(), (s > u.mean()).mean(), s.mean() > u.mean()))
        r = pd.DataFrame(rows, columns=["tahun", "ex", "exc", "menang", "bulan"])
        out["robust"].append(dict(layer=name, n=len(r), selisih=r.ex.mean()*100, selisih_dipotong=r.exc.mean()*100, menang=r.menang.mean()*100, periode_menang=r.bulan.mean()*100))
        out["tahunan"] += [dict(layer=name, tahun=int(y), selisih=float(a.ex*100), selisih_dipotong=float(a.exc*100)) for y, a in r.groupby("tahun").mean().iterrows()]
        # portofolio: 8 saham teratas, ganti tiap 20 hari, dirata-rata dari 4 jadwal mulai
        res = {k: [] for k in ("Sinyal", "Sinyal + porsi regime", "Semua saham")}
        dr = adj.pct_change(fill_method=None).clip(-.36, .36).fillna(0)
        for off in range(0, H, 5):
            hold = {k: pd.Series(0.0, index=ix) for k in res}; prev = {}
            for i in range(start+off, len(ix)-1, H):
                g = P["gabungan"].iloc[i].dropna(); 
                if len(g) < TOP*2: continue
                top = list(g.nlargest(TOP).index); j = slice(i+2, min(i+2+H, len(ix)))        # sinyal di penutupan hari i, eksekusi penutupan hari i+1
                def path(n): c = (1+dr[n].iloc[j]).cumprod(); v = c.mean(axis=1); return v/v.shift(1).fillna(1)-1
                w = EXP[E.regime_label(sc.iloc[i])] if sc.iloc[i] == sc.iloc[i] else .6
                turn = len(set(top)-set(prev.get("t", [])))/TOP
                a = path(top); b = a*w; c = path(list(g.index))
                if len(a) == 0: continue
                a.iloc[0] -= turn*COST[name]; b.iloc[0] -= turn*COST[name]*w+abs(w-prev.get("w", w))*COST[name]/2; prev = dict(t=top, w=w)
                for k, v in zip(res, (a, b, c)): hold[k].iloc[j] = v.values
            for k in res: res[k].append((1+hold[k].iloc[start+H:]).cumprod())
        for k in res: curves[f"{name}: {k}"] = sum(res[k])/len(res[k])
    curves["IHSG"] = (1+m.pct_change().iloc[start+H:]).cumprod()
    C = pd.DataFrame(curves); C = C/C.iloc[0]
    for k, c in C.items():
        y = len(c)/245; r = c.pct_change(); out["stats"].append(dict(portofolio=k, imbal_tahunan=(c.iloc[-1]**(1/y)-1)*100, total=(c.iloc[-1]-1)*100, volatilitas=r.std()*np.sqrt(245)*100, drawdown=(c/c.cummax()-1).min()*100, sharpe=r.mean()/r.std()*np.sqrt(245)))
    W = C.iloc[::10]; W = W if W.index[-1] == C.index[-1] else pd.concat([W, C.iloc[[-1]]])
    out["curve"] = [dict(tanggal=str(i.date()), **{k: round(v*100, 2) for k, v in r.items()}) for i, r in W.iterrows()]
    out["mulai"] = str(C.index[0].date()); out["dividen"] = dividend_study(raw, p, B, F); return out

def dividend_study(raw, p, B, F):
    """Buy the rumour, sell the news pada kejadian yang tanggalnya pasti: ex-date dividen (yield >= 1%)."""
    ar = B["r"].sub(B["beta"].shift(1).mul(B["m"], axis=0)); liq = F["value"] >= 2; D = raw["Dividends"].reindex(columns=ar.columns).reindex(p["ix"]).fillna(0)
    base = ar.where(liq).stack().mean(); ev = []
    for t in ar:
        a = ar[t].values
        for i in np.where(D[t].values > 0)[0]:
            if i < 160 or i+20 > len(a) or not liq[t].iloc[i-1]: continue
            y = D[t].iloc[i]/p["close"][t].iloc[i-1]; w = a[i-20:i+20]
            if .01 <= y <= .3 and not np.isnan(w).any(): ev.append(np.r_[y, w-base])        # dikurangi rata-rata harian agar bias saham yang bertahan hilang
    e = np.array(ev); c = e[:, 1:].cumsum(axis=1)*100; se = c.std(axis=0)/np.sqrt(len(c)); pre, post = c[:, 19], c[:, -1]-c[:, 19]
    f = lambda x: dict(rata=x.mean(), t=x.mean()/x.std()*np.sqrt(len(x)), naik=(x > 0).mean()*100)
    return dict(n=len(e), sebelum=f(pre), sesudah=f(post), kurva=[dict(hari=int(h), car=float(v), lo=float(v-1.96*s), hi=float(v+1.96*s)) for h, v, s in zip(range(-20, 20), c.mean(axis=0), se)])
