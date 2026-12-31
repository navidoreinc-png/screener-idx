"""Catatan rekomendasi: setiap rekomendasi disimpan saat terbit, lalu dinilai dengan harga sesudahnya. Level tidak pernah diubah setelah dicatat.
Aturan: beli di penutupan hari bursa berikutnya; jual di target, stop, atau akhir periode. Hasil termasuk dividen, setelah biaya 0,6%.
Saham yang masih terbuka di jangka waktu yang sama tidak dicatat ulang."""
import os
import numpy as np, pandas as pd
import engine as E
FILE = "catatan/rekomendasi.csv"; VERSI = "v2"; BIAYA = .006
BUKA = ("Menunggu", "Berjalan")
COL = "tanggal hari horizon layer kode nama harga target stop perkiraan versi status tgl_masuk harga_masuk tgl_keluar harga_keluar hasil ihsg hari_ke".split()

def load(): return pd.read_csv(FILE) if os.path.exists(FILE) else pd.DataFrame(columns=COL)
def kode_terbuka():
    d = load(); return sorted(set(d[d.status.isin(BUKA)].kode)) if len(d) else []

def nilai(raw, r):
    ix = raw["Close"][E.IDX].dropna().index; t = r["kode"]+".JK"
    if t not in raw["Close"]: return r
    g = lambda k: raw[k][t].reindex(ix).values.astype(float); o, h, l, c, dv = g("Open"), g("High"), g("Low"), g("Close"), np.nan_to_num(g("Dividends")); m = raw["Close"][E.IDX].reindex(ix).values
    i = ix.searchsorted(pd.Timestamp(r["tanggal"]), side="right")-1; last = len(ix)-1
    if i < 0 or not c[i] > 0: return r
    f = c[i]/r["harga"]; f = f if abs(f-1) > .02 else 1.                 # stock split setelah dicatat: level ikut disesuaikan
    tg, st = r["target"]*f, r["stop"]*f; r = dict(r)
    if i+1 > last or not c[i+1] > 0: r["status"] = "Menunggu"; return r
    e = c[i+1]; r.update(tgl_masuk=str(ix[i+1].date()), harga_masuk=e/f)
    if e >= tg or e <= st: r.update(status="Batal", tgl_keluar=r["tgl_masuk"], harga_keluar=e/f, hasil=np.nan, ihsg=np.nan, hari_ke=0); return r
    end, div, x, how, q = min(i+1+int(r["hari"]), last), 0., e, "Berjalan", i+1
    for q in range(i+2, end+1):
        if np.isnan(c[q]): continue
        div += dv[q]
        if l[q] <= st: x, how = min(o[q] if o[q] > 0 else st, st), "Kena stop"; break
        if h[q] >= tg: x, how = max(tg, np.nan_to_num(o[q])), "Kena target"; break
        x = c[q]
    else:
        q = end; how = "Selesai" if end == i+1+int(r["hari"]) else "Berjalan"
    r.update(status=how, tgl_keluar=str(ix[q].date()), harga_keluar=x/f, hasil=((x+div)/e-1-BIAYA)*100, ihsg=(m[q]/m[i+1]-1)*100, hari_ke=q-i-1); return r

def perbarui(raw, rec, tanggal, versi=VERSI):
    os.makedirs("catatan", exist_ok=True); d = load(); rows = [nilai(raw, r) if r["status"] in BUKA else r for r in d.to_dict("records")]
    buka = {(r["hari"], r["kode"]) for r in rows if r["status"] in BUKA} | {(r["hari"], r["kode"]) for r in rows if r["tanggal"] == tanggal}
    for x in rec:
        if (x["hari"], x["kode"]) in buka: continue
        rows.append(nilai(raw, {**dict.fromkeys(COL), **{k: x[k] for k in ("hari", "horizon", "layer", "kode", "nama", "harga", "target", "stop", "perkiraan")}, "tanggal": tanggal, "versi": versi, "status": "Menunggu"}))
    out = pd.DataFrame(rows, columns=COL); out[["perkiraan", "harga_masuk", "harga_keluar", "hasil", "ihsg"]] = out[["perkiraan", "harga_masuk", "harga_keluar", "hasil", "ihsg"]].astype(float).round(3); out.to_csv(FILE, index=False); return out
