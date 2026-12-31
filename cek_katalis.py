"""Periksa catalysts.csv dan universe.py sebelum dinaikkan. Jalankan: python cek_katalis.py  (keluar dengan kode 1 bila ada masalah)"""
import csv, sys
import pandas as pd
from universe import LQ45, CANDIDATES, LQ45_SAMPAI
KOL = ["judul", "saham", "arah", "peluang", "dampak_pct", "mulai", "tanggal_event", "tipe", "sumber", "catatan"]
BATAS = {"tema": 8, "jadwal": 15, "kejutan": 20}          # dampak maksimum (%) per tipe
def periksa(f="catalysts.csv"):
    e = []
    if len(set(LQ45)) != 45: e.append(f"LQ45 berisi {len(set(LQ45))} saham unik, seharusnya 45")
    pd.Timestamp(LQ45_SAMPAI)
    with open(f, newline="", encoding="utf-8") as h: baris = [r for r in csv.reader(h) if r]
    salah = [i for i, r in enumerate(baris, 1) if len(r) != len(KOL)]
    if salah: return e+[f"Jumlah kolom salah di baris {salah}: teks yang berisi koma harus diapit tanda kutip ganda"]
    d = pd.read_csv(f, dtype=str, keep_default_na=False)
    if list(d.columns) != KOL: return e+[f"Kolom harus persis: {KOL}"]
    kenal = set(LQ45+CANDIDATES)
    for i, r in d.iterrows():
        t = f"Baris {i+2} ({r.judul[:40]}): "
        if asing := [s for s in r.saham.split() if s not in kenal]: e.append(t+f"kode tidak ada di universe.py: {asing}")
        if not r.saham.split(): e.append(t+"saham kosong")
        if r.arah not in ("1", "-1"): e.append(t+"arah harus 1 atau -1")
        if r.tipe not in BATAS: e.append(t+f"tipe harus salah satu dari {list(BATAS)}"); continue
        try:
            if not 0 < float(r.peluang) <= 1: e.append(t+"peluang harus 0-1")
            if not 0 < float(r.dampak_pct) <= BATAS[r.tipe]: e.append(t+f"dampak_pct untuk {r.tipe} maksimum {BATAS[r.tipe]}")
        except ValueError: e.append(t+"peluang/dampak_pct bukan angka")
        for k in ("mulai", "tanggal_event"):
            if r[k]:
                try: pd.to_datetime(r[k], format="%Y-%m-%d")
                except ValueError: e.append(t+f"{k} harus YYYY-MM-DD")
        if not r.mulai: e.append(t+"mulai kosong")
        if (r.tipe == "jadwal") != bool(r.tanggal_event): e.append(t+"tanggal_event wajib untuk jadwal, dan kosong untuk tema/kejutan")
        if not r.sumber.startswith("https://"): e.append(t+"sumber harus tautan https")
    g = d.assign(s=d.saham.str.split()).explode("s"); dup = g[g.duplicated(["judul", "s", "arah"])]
    if len(dup): e.append(f"Katalis ganda: {dup[['judul', 's']].values.tolist()[:5]}")
    return e
if __name__ == "__main__":
    e = periksa(); print("\n".join(e) if e else "Aman: catalysts.csv dan universe.py valid"); sys.exit(bool(e))
