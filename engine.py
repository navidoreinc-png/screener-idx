"""Mesin kuantitatif: fitur, regime IHSG, beta, skor per pilar. Dipakai bersama oleh screener dan backtest,
sehingga angka yang diuji sama dengan angka yang dipakai untuk sinyal."""
import numpy as np, pandas as pd
from scipy.stats import norm

HORIZON = 20          # hari bursa (~1 bulan)
BETA_WIN = 120
IDX = "^JKSE"

def panel(raw, tickers):
    """Rapikan data harian ke kalender bursa BEI."""
    ix = raw["Close"][IDX].dropna().index
    g = lambda k: raw[k][tickers].loc[ix].astype(float)
    adj = g("Adj Close").ffill(limit=3)
    return dict(ix=ix, adj=adj, close=g("Close"), high=g("High"), low=g("Low"), vol=g("Volume").fillna(0),
                ihsg=raw["Close"][IDX].loc[ix].astype(float))

def rank_z(df, mask):
    """Ranking lintas saham per hari -> skor normal; tahan outlier (saham gorengan)."""
    r = df.where(mask).rank(axis=1); n = r.count(axis=1)
    u = r.sub(.5).div(n, axis=0)
    return pd.DataFrame(norm.ppf(u), index=df.index, columns=df.columns)

def beta_block(p):
    r = p["adj"].pct_change(fill_method=None).clip(-.36, .36); m = p["ihsg"].pct_change()
    n = BETA_WIN; mb, vm = m.rolling(n).mean(), m.rolling(n).var(ddof=0)
    cov = r.mul(m, axis=0).rolling(n, min_periods=int(n*.8)).mean() - r.rolling(n, min_periods=int(n*.8)).mean().mul(mb, axis=0)
    raw = cov.div(vm, axis=0)
    beta = .67*raw + .33                                   # penyusutan Blume
    alpha = r.rolling(n, min_periods=int(n*.8)).mean() - raw.mul(mb, axis=0)
    rv = (r.rolling(n, min_periods=int(n*.8)).var(ddof=0) - (raw**2).mul(vm, axis=0)).clip(lower=1e-8)
    idio = rv**.5
    up, dn = m.where(m > 0), m.where(m < 0)
    def part(x):   # beta saat IHSG naik / turun
        c = r.mul(x, axis=0); k = x.notna().rolling(n).sum(); 
        rr = r.where(x.notna(), axis=0) if False else r.mul(x.notna().astype(float).replace(0, np.nan), axis=0)
        ex, er = x.rolling(n, min_periods=30).mean(), rr.rolling(n, min_periods=30).mean()
        return (c.rolling(n, min_periods=30).mean() - er.mul(ex, axis=0)).div((x**2).rolling(n, min_periods=30).mean() - ex**2, axis=0)
    return dict(r=r, m=m, beta=beta, alphaT=alpha/idio*np.sqrt(n), idio=idio, beta_up=part(up), beta_dn=part(dn))

def features(p, B):
    A, C, H, L, V, r = p["adj"], p["close"], p["high"], p["low"], p["vol"], B["r"]
    ew = lambda x, n: x.ewm(span=n, adjust=False, min_periods=n).mean()
    F = {}
    F["ma20"] = A/A.rolling(20).mean()-1; F["ma50"] = A/A.rolling(50).mean()-1; F["ma200"] = A/A.rolling(200).mean()-1
    F["hi52"] = A/A.rolling(250, min_periods=150).max()-1
    F["mom6"] = A.shift(20)/A.shift(125)-1; F["ret20"] = A/A.shift(20)-1; F["ret5"] = A/A.shift(5)-1
    macd = ew(A, 12)-ew(A, 26); F["macdh"] = (macd-ew(macd, 9))/A
    d = A.diff(); up = d.clip(lower=0).ewm(alpha=1/14, min_periods=14).mean(); dn = (-d.clip(upper=0)).ewm(alpha=1/14, min_periods=14).mean()
    F["rsi"] = 100-100/(1+up/dn)
    pc = C.shift(1); tr = np.maximum(H-L, np.maximum((H-pc).abs(), (L-pc).abs())); F["atr"] = tr.rolling(14).mean()/C
    F["relvol"] = np.log((V.rolling(5).mean()+1)/(V.rolling(60).mean()+1))
    F["volpress"] = F["relvol"].clip(-1.5, 1.5)*np.sign(F["ret5"])
    clv = ((2*C-H-L)/(H-L).replace(0, np.nan)).fillna(0)
    vs = V.rolling(20).sum().replace(0, np.nan)
    F["cmf"] = (clv*V).rolling(20).sum()/vs; F["obv"] = (np.sign(r)*V).rolling(20).sum()/vs
    F["vwap"] = C/((C*V).rolling(20).sum()/vs)-1
    F["value"] = (C*V).rolling(20).median()/1e9
    F["sup"], F["res"] = L.where(V > 0).rolling(20, min_periods=10).min(), H.where(V > 0).rolling(20, min_periods=10).max()
    return F

# ---------- 1. ARAH IHSG ----------
REG = ["ma50", "ma200", "mom20", "rsi", "breadth", "usdidr20", "eido_rel20", "eem20", "vix", "us10y20"]
def regime_features(raw, p):
    ix, m = p["ix"], p["ihsg"]
    # data luar negeri digeser 1 hari: saat bursa Jakarta tutup, bursa AS hari itu belum buka
    f = lambda t: raw["Close"][t].astype(float).ffill().shift(1).reindex(ix).ffill()
    d = m.diff(); u, w = d.clip(lower=0).ewm(alpha=1/14).mean(), (-d.clip(upper=0)).ewm(alpha=1/14).mean()
    A = p["adj"]; above = (A > A.rolling(50).mean()).where(A.rolling(50).mean().notna())
    X = pd.DataFrame({"ma50": m/m.rolling(50).mean()-1, "ma200": m/m.rolling(200).mean()-1, "mom20": m/m.shift(20)-1,
        "rsi": 100-100/(1+u/w), "breadth": above.astype(float).mean(axis=1),
        "usdidr20": f("IDR=X").pct_change(20), "eido_rel20": f("EIDO").pct_change(20)-f("EEM").pct_change(20),
        "eem20": f("EEM").pct_change(20), "vix": f("^VIX"), "us10y20": f("^TNX").diff(20)}, index=ix)
    return X[REG]

CHECKS = {"ma50": "IHSG di atas MA50", "ma200": "IHSG di atas MA200", "breadth": "Mayoritas saham di atas MA50",
          "usdidr20": "Rupiah menguat 20 hari", "eido_rel20": "Asing: EIDO unggul atas EEM 20 hari"}
def regime_score(X):
    """Checklist 0-5 dengan ambang tetap (tidak dioptimasi)."""
    S = pd.DataFrame({"ma50": X["ma50"] > 0, "ma200": X["ma200"] > 0, "breadth": X["breadth"] > .5,
                      "usdidr20": X["usdidr20"] < 0, "eido_rel20": X["eido_rel20"] > 0}).astype(int)
    return S.sum(axis=1).where(X[list(S)].notna().all(axis=1)), S

def regime_stats(score, m, upto=None, k=8):
    """Hasil historis IHSG 20 hari ke depan per kelompok skor (0-1 defensif, 2-3 netral, 4-5 ofensif).
    Disusutkan ke rata-rata jangka panjang karena jendela 20 hari saling tumpang tindih (n efektif = n/20)."""
    fwd = (m.shift(-HORIZON)/m-1); ok = score.notna() & fwd.notna()
    if upto is not None: ok &= pd.Series(np.arange(len(m)) <= upto-HORIZON-1, index=m.index)
    g = pd.cut(score[ok], [-1, 1, 3, 5], labels=["Defensif", "Netral", "Ofensif"]); f = fwd[ok]; rows = {}
    for lab in ["Defensif", "Netral", "Ofensif"]:
        x = f[g == lab]; n = len(x)/HORIZON; w = n/(n+k)
        rows[lab] = dict(n=len(x), mean=x.mean(), up=(x > 0).mean(), p10=x.quantile(.1), p90=x.quantile(.9),
                         e=w*x.mean()+(1-w)*f.mean(), p=w*(x > 0).mean()+(1-w)*(f > 0).mean())
    return pd.DataFrame(rows).T
def regime_label(s): return "Defensif" if s <= 1 else "Netral" if s <= 3 else "Ofensif"

# ---------- 2. SKOR PILAR ----------
TILT = {"Defensif": -1.0, "Netral": 0.0, "Ofensif": 1.0}   # IHSG diprediksi naik -> cari beta tinggi; turun -> beta rendah
def pillars(p, B, F, mask, score):
    z = lambda x: rank_z(x, mask)
    mean = lambda *a: sum(x.fillna(0) for x in a).where(mask)/len(a)
    tek = mean(z(F["ma200"]), z(F["hi52"]), z(F["mom6"]), z(F["macdh"]))
    vol = mean(z(F["cmf"]), z(F["obv"]), z(F["volpress"]), z(F["vwap"]))
    tilt = score.map(lambda s: TILT[regime_label(s)] if s == s else 0.0)
    bet = (z(B["alphaT"]).fillna(0) + z(B["beta"]).fillna(0).mul(tilt, axis=0)).where(mask)
    return dict(teknikal=z(tek), volume=z(vol), beta=z(bet))

W = {"sentimen": .10, "beta": .35, "teknikal": .35, "volume": .20}      # sentimen = katalis saja; diturunkan dari 35% setelah uji flashback
def quant_score(P):
    k = ["beta", "teknikal", "volume"]; s = sum(W[i] for i in k)
    return sum(P[i].fillna(0)*W[i]/s for i in k).where(P["teknikal"].notna())
