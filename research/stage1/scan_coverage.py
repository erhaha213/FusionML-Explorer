import sys, re, pathlib, collections
root = pathlib.Path(sys.argv[1])
rows = collections.defaultdict(lambda: dict(files=0, pts=0, emin=1e9, emax=0, withdy=0, codes=collections.Counter(), units=collections.Counter(), years=[], entries=set()))
for f in root.rglob("*/xs/*.txt"):
    rel = f.relative_to(root).parts
    key = "/".join(rel[:3])
    r = rows[key]; r["files"] += 1
    txt = f.read_text(encoding="utf-8", errors="replace").splitlines()
    code = next((l.split(":",1)[1].strip() for l in txt if "Reaction code:" in l), "?")
    yr = next((l.split(":",1)[1].strip() for l in txt if l.strip().startswith("#   Year:")), "?")
    ent = next((l.split(":",1)[1].strip().split()[0] for l in txt if "Entry id:" in l), "?")
    hdr = next((l for l in txt if l.startswith("#") and "data(" in l), "")
    r["units"][hdr.split()[-2] if hdr else "?"] += 1
    r["codes"][code.split(",")[-1].rstrip(")") if code!="?" else "?"] += 1
    r["years"].append(yr); r["entries"].add(ent.split("-")[0])
    for l in txt:
        if l.startswith("#") or not l.strip(): continue
        p = l.split()
        try: x=float(p[0]); y=float(p[2]); dy=float(p[3])
        except Exception: continue
        r["pts"] += 1; r["emin"]=min(r["emin"],x); r["emax"]=max(r["emax"],x)
        if dy>0: r["withdy"] += 1
for k,r in sorted(rows.items()):
    ys=[int(y) for y in r["years"] if y.isdigit()]
    print(f"{k:22s} files={r['files']:3d} entries={len(r['entries']):3d} pts={r['pts']:5d} E_lab=[{r['emin']:.3g},{r['emax']:.3g}] MeV  dy>0={r['withdy']/max(r['pts'],1):.0%} years={min(ys) if ys else '?'}-{max(ys) if ys else '?'} quantities={dict(r['codes'])} units={dict(r['units'])}")
