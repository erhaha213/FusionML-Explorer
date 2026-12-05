import sys, pathlib
def fl(s):
    s = s.strip()
    if not s: return 0.0
    for i in range(1, len(s)):
        if s[i] in "+-" and s[i-1] not in "eE":
            s = s[:i] + "E" + s[i:]; break
    return float(s)
def main():
  for path in sys.argv[1:]:
      lines = pathlib.Path(path).read_text().splitlines()
      print("==", pathlib.Path(path).name, "|", lines[5][:66].strip() if len(lines) > 5 else "")
      secs = {}
      for l in lines:
          if len(l) < 75: continue
          try: mf = int(l[70:72]); mt = int(l[72:75])
          except ValueError: continue
          if mf == 3 and mt > 0: secs.setdefault(mt, []).append(l[:66])
      for mt, sl in sorted(secs.items()):
          # TAB1: HEAD, CONT(NR,NP), interp lines, data
          nr = int(sl[1][44:55]); np_ = int(sl[1][55:66])
          ni = (nr * 2 + 5) // 6
          vals = []
          for l in sl[2 + ni:]:
              for k in range(6): vals.append(fl(l[11*k:11*k+11]))
          vals = vals[:2*np_]; E = vals[0::2]; xs = vals[1::2]
          mx = max(range(len(xs)), key=lambda i: xs[i])
          print(f"  MT={mt:4d} QI={fl(sl[1][11:22])/1e6:8.4f} MeV  NP={np_:4d}  E_lab=[{E[0]/1e3:.3g} keV, {E[-1]/1e6:.3g} MeV]  sigma_max={xs[mx]:.3g} b at {E[mx]/1e3:.4g} keV")
if __name__ == "__main__":
    main()
