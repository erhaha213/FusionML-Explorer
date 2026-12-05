"""Stage-1 feasibility probe: EXFOR (exfortables_py) vs ENDF/B-VIII.0 for light-ion fusion reactions."""
import sys, re, math, pathlib, collections
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from endf_mf3 import fl  # reuse ENDF float parser
AME, EXF, ENDF = map(pathlib.Path, sys.argv[1:4])
WINDOW = "--window" in sys.argv  # apply blueprint training windows: 10 keV <= E_cm < lowest breakup threshold
WIN = {"T(d,n)4He": (0.010, 2.225), "D(d,n)3He": (0.010, 2.225), "D(d,p)T": (0.010, 2.225), "3He(d,p)4He": (0.010, 1.461)}
U_MEV, ME, ALPHA = 931.49410372, 0.51099895069, 7.2973525643e-3   # CODATA 2022 (scipy 1.16)
mass = {}
for l in AME.read_text().splitlines()[36:]:
    l = l.replace("#", ".")
    try: Z, A, el = int(l[9:14]), int(l[14:19]), l[20:23].strip()
    except ValueError: continue
    m = re.search(r"(\d+)\s+(\d+\.\d+)\s+(\d+\.\d+)\s*$", l)
    if m: mass[(Z, A)] = (int(m.group(1)) + float(m.group(2)) * 1e-6) * U_MEV - Z * ME  # nuclear mass (e-binding < 100 eV ignored here)
def ecm(T, m1, m2): return math.sqrt((m1 + m2) ** 2 + 2 * m2 * T) - m1 - m2
def gamow(z1, z2, m1, m2): mu = m1 * m2 / (m1 + m2); return 2 * mu * (math.pi * ALPHA * z1 * z2) ** 2  # MeV
def endf_curve(path, mt):
    secs = [l[:66] for l in path.read_text().splitlines() if len(l) >= 75 and l[70:72].strip() == "3" and l[72:75].strip() == str(mt)]
    nr, n = int(secs[1][44:55]), int(secs[1][55:66]); v = []
    for l in secs[2 + (2 * nr + 5) // 6:]: v += [fl(l[11 * k:11 * k + 11]) for k in range(6)]
    return np.array(v[0:2 * n:2]) / 1e6, np.array(v[1:2 * n:2])
R = {  # name: list of (exfor dir, proj(Z,A), targ(Z,A)), ENDF file, MT
 "T(d,n)4He":   ([("d/H-3/d-n", (1, 2), (1, 3))], "d-001_H_003.endf", 50),
 "D(d,n)3He":   ([("d/H-2/d-n", (1, 2), (1, 2))], "d-001_H_002.endf", 50),
 "D(d,p)T":     ([("d/H-2/d-p", (1, 2), (1, 2))], "d-001_H_002.endf", 600),
 "3He(d,p)4He": ([("d/He-3/d-p", (1, 2), (2, 3)), ("h/H-2/h-p", (2, 3), (1, 2))], "d-002_He_003.endf", 600),
}
KEEP = {"SIG", "SFC"}
print(f"{'reaction':12s} {'files':>5s} {'exp':>4s} {'entries':>7s} {'pts':>5s} {'Ecm range (keV)':>18s} {'dy%':>4s} {'zero':>4s} {'dex(sig)':>8s} {'dex(S)':>6s} | vs ENDF/B-VIII.0 in-range: n  med|dlog10|  p90")
for name, (srcs, ef, mt) in R.items():
    Ecm, S, sig, ent, hasdy, zeros, nfiles, nexp, src = [], [], [], set(), 0, 0, 0, 0, []
    for d, p, t in srcs:
        m1, m2 = mass[p], mass[t]; EG = gamow(p[0], t[0], m1, m2)
        for f in sorted((EXF / d / "xs").glob("*.txt")):
            nfiles += 1; txt = f.read_text(encoding="utf-8", errors="replace").splitlines()
            code = next(l for l in txt if "Reaction code" in l); qty = code.split(",,")[-1].strip(" )").split(",")[-1]
            if qty not in KEEP: continue
            nexp += 1; cm = any("E_in_cm" in l for l in txt); unit = "B*EV" if any("data(B*EV)" in l for l in txt) else "B"
            eid = next(l for l in txt if "Entry id" in l).split(":")[1].split()[0]
            for l in txt:
                if l.startswith("#") or not l.strip(): continue
                x, dx, y, dy = map(float, l.split()[:4])
                if y <= 0: zeros += 1; continue
                E = x if cm else ecm(x, m1, m2)
                if E <= 0: continue
                if WINDOW and not (WIN[name][0] <= E < WIN[name][1]): continue
                g = math.exp(math.sqrt(EG / E))
                if unit == "B*EV": s_ = y / 1e6; sg = s_ / E / g        # b*MeV, b
                else: sg = y; s_ = y * E * g
                Ecm.append(E); S.append(s_); sig.append(sg); src.append(f.name[:60] + ' [' + qty + ',' + ('cm' if cm else 'lab') + ']'); ent.add(eid.split("-")[0]); hasdy += dy > 0
    Ecm, S, sig = map(np.array, (Ecm, S, sig)); src = np.array(src)
    fin = np.isfinite(S) & np.isfinite(sig) & (S > 0) & (sig > 0); nbad = (~fin).sum(); print('   nonfinite from:', sorted(set(src[~fin]))) if nbad else None; Ecm, S, sig, src = Ecm[fin], S[fin], sig[fin], src[fin]
    if nbad: print(f'  [{name}] dropped {nbad} non-finite points (e.g. exp overflow at very low E)')
    eE, eX = endf_curve(ENDF / ef, mt); m1, m2 = mass[(1, 2)], mass[srcs[0][2]]
    eEcm = np.array([ecm(e, m1, m2) for e in eE]); EG = gamow(1, srcs[0][2][0], m1, m2)
    eS = eX * eEcm * np.exp(np.sqrt(EG / eEcm)); k = (eX > 0) & np.isfinite(eS); eEcm, eS = eEcm[k], eS[k]
    ok = (Ecm >= eEcm[0]) & (Ecm <= eEcm[-1])
    Si = np.exp(np.interp(np.log(Ecm[ok]), np.log(eEcm), np.log(eS)))
    r = np.abs(np.log10(S[ok] / Si))
    print(f"{name:12s} {nfiles:5d} {nexp:4d} {len(ent):7d} {len(Ecm):5d} {Ecm.min()*1e3:8.2f}-{Ecm.max()*1e3:9.0f} {100*hasdy/len(Ecm):4.0f} {zeros:4d} {np.ptp(np.log10(sig)):8.1f} {np.ptp(np.log10(S)):6.1f} | {ok.sum():5d}  {np.median(r):.3f}      {np.percentile(r,90):.3f}")

    lr = np.log10(S[ok] / Si); so = src[ok]
    for fn in sorted(set(so)):
        k = so == fn; med = np.median(lr[k])
        if abs(med) > 0.15: print(f"     outlier file: median log10(exp/ENDF)={med:+.2f} n={k.sum():3d}  {fn}")
