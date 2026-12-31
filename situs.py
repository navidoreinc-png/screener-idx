"""Menulis data untuk situs di folder situs/. Unggah folder itu ke hosting statis (misalnya GitHub Pages) agar bisa dibuka."""
import json, os
import numpy as np, pandas as pd
SEK = {'Basic Materials':'Bahan baku','Energy':'Energi','Consumer Defensive':'Konsumsi primer','Financial Services':'Keuangan','Consumer Cyclical':'Konsumsi siklikal','Communication Services':'Telko dan media','Real Estate':'Properti','Industrials':'Industri','Utilities':'Utilitas','Healthcare':'Kesehatan','Technology':'Teknologi'}
def clean(o):
    if isinstance(o, dict): return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)): return [clean(v) for v in o]
    if isinstance(o, (float, np.floating)): return None if o != o or abs(o) == np.inf else round(float(o), 4)
    if isinstance(o, np.integer): return int(o)
    return o
def export(raw, R, K, reg, ex, nw, bt, rec, ih, acc, sim, yr, cat=None, folder="situs/data", auto=()):
    os.makedirs(folder, exist_ok=True); p, B, F, sc = ex["p"], ex["B"], ex["F"], ex["score"]; m = p["ihsg"]
    def w(n, rows): open(f"{folder}/{n}.json", "w").write("[\n"+",\n".join(json.dumps(clean(r), ensure_ascii=False, separators=(",", ":")) for r in rows)+"\n]")
    w("regime", [{k: v for k, v in reg.items() if k not in ("checks", "stat")}]); w("syarat", reg["checks"])
    w("ihsg", pd.DataFrame(dict(tanggal=[str(x.date()) for x in p["ix"]], ihsg=m.values, ma50=m.rolling(50).mean().values, ma200=m.rolling(200).mean().values, skor=sc.values)).tail(250).to_dict("records"))
    c = "layer rank nama sektor sinyal skor close e_total lo hi p_outperform beta_val beta_up beta_dn sentimen beta teknikal volume katalis rsi sup res stop target value cap potensi per earningsGrowth revenueGrowth returnOnEquity upside ret20".split()
    s = R[c].copy(); s.insert(0, "kode", s.index); w("saham", s.to_dict("records"))
    w("katalis", K[K.kode.isin(R.index)].to_dict("records")); w("berita", [dict(kode=k, tanggal=b["tanggal"], judul=b["judul"], url=b["url"]) for k in R.index for b in (nw.get(k) or {}).get("berita", [])[:4]])
    f = pd.DataFrame(dict(sektor=R.sektor.map(SEK).fillna("Lain"), d=R.ret20-(m.iloc[-1]/m.iloc[-21]-1))).groupby("sektor").d.agg(["median", "size"]).reset_index(); w("sektor", [dict(sektor=x.sektor, selisih=x["median"]*100, n=x["size"]) for _, x in f.sort_values("median", ascending=False).iterrows()])
    w("ujibeta", bt["beta"]); w("ujitahun", bt["tahunan"]); w("ujirobust", bt["robust"]); w("ujidividen", bt["dividen"]["kurva"])
    v = bt["dividen"]; w("ujidivstat", [dict(n=v["n"], sebelum=v["sebelum"]["rata"], sesudah=v["sesudah"]["rata"], t=v["sesudah"]["t"])])
    w("katalisauto", list(auto))
    if cat is not None: w("catatan", cat.to_dict("records"))
    if os.path.exists("data/uji_bulanan.json"): w("ujibulanan", json.load(open("data/uji_bulanan.json")))
    w("rekomendasi", rec); w("rekihsg", ih); w("akurasi", acc); w("simulasi", sim); w("simtahun", yr)
    px = [f"{k},{t.date()},{o:.2f},{h:.2f},{l:.2f},{c_:.2f},{v_/1e6:.2f}" for k in R.index for t, o, h, l, c_, v_ in zip(p["ix"][-90:], raw["Open"][k+".JK"].reindex(p["ix"][-90:]), p["high"][k+".JK"].tail(90), p["low"][k+".JK"].tail(90), p["close"][k+".JK"].tail(90), p["vol"][k+".JK"].tail(90)) if c_ == c_]
    open(f"{folder}/harga.csv", "w").write("kode,tanggal,o,h,l,c,v\n"+"\n".join(px))
