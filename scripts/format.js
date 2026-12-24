// Number and unit formatting (DOM-free, unit-tested in tests/frontend).

const SUPERSCRIPT = { "-": "⁻", 0: "⁰", 1: "¹", 2: "²", 3: "³", 4: "⁴", 5: "⁵", 6: "⁶", 7: "⁷", 8: "⁸", 9: "⁹" };
export const NBSP = " ";
export const DASH = "—";

const isNum = (x) => typeof x === "number" && Number.isFinite(x);

export function superscript(n) {
  return String(n).split("").map((c) => SUPERSCRIPT[c] ?? c).join("");
}

/** Scientific notation with Unicode exponent: 4.7 × 10⁻⁷. */
export function fmtSci(x, sig = 3) {
  if (!isNum(x)) return DASH;
  if (x === 0) return "0";
  const [mantissa, exponent] = x.toExponential(sig - 1).split("e");
  const exp = Number(exponent);
  return exp === 0 ? mantissa : `${mantissa}${NBSP}×${NBSP}10${superscript(exp)}`;
}

/** Significant-figure formatting that switches to scientific notation for very large or small values. */
export function fmt(x, sig = 4) {
  if (!isNum(x)) return DASH;
  if (x === 0) return "0";
  const a = Math.abs(x);
  if (a >= 1e6 || a < 1e-3) return fmtSci(x, sig);
  return String(Number(x.toPrecision(sig)));
}

/** Energy given in MeV, shown in eV, keV or MeV as appropriate. */
export function fmtEnergyMeV(mev, sig = 4) {
  if (!isNum(mev)) return DASH;
  const a = Math.abs(mev);
  if (a !== 0 && a < 1e-3) return `${fmt(mev * 1e6, sig)}${NBSP}eV`;
  if (a !== 0 && a < 1) return `${fmt(mev * 1e3, sig)}${NBSP}keV`;
  return `${fmt(mev, sig)}${NBSP}MeV`;
}

export function fmtEnergyKeV(kev, sig = 4) {
  return isNum(kev) ? fmtEnergyMeV(kev / 1000, sig) : DASH;
}

/** Value with a 1σ uncertainty, e.g. "17.58930 MeV ± 4.7 × 10⁻⁷ MeV". */
export function fmtWithUnc(value, unc, unit, sig = 7) {
  if (!isNum(value)) return DASH;
  const v = `${fmt(value, sig)}${NBSP}${unit}`;
  return isNum(unc) && unc > 0 ? `${v} ± ${fmtSci(unc, 2)}${NBSP}${unit}` : v;
}

/** Multiplicative factor equivalent of a log10 half-width: 0.037 dex → ×1.09. */
export function fmtFactor(dex) {
  return isNum(dex) ? `×${(10 ** dex).toFixed(2)}` : DASH;
}

export function fmtPct(fraction, digits = 0) {
  return isNum(fraction) ? `${(100 * fraction).toFixed(digits)}${NBSP}%` : DASH;
}

/** S-factor in keV·b, shown in MeV·b when ≥ 1000 keV·b. */
export function fmtSFactor(keVb, sig = 4) {
  if (!isNum(keVb)) return DASH;
  return Math.abs(keVb) >= 1000 ? `${fmt(keVb / 1000, sig)}${NBSP}MeV·b` : `${fmt(keVb, sig)}${NBSP}keV·b`;
}

/** Value ± uncertainty in one shared unit, chosen from the value: "27.58 ± 0.96 MeV·b". */
export function fmtQuantityWithUnc(kind, value, unc, sig = 4) {
  if (!isNum(value)) return DASH;
  const a = Math.abs(value);
  const [scale, unit] =
    kind === "S"
      ? a >= 1000 ? [1e-3, "MeV·b"] : [1, "keV·b"]
      : a !== 0 && a < 1e-6 ? [1, "b"] : a !== 0 && a < 1e-3 ? [1e6, "µb"] : a !== 0 && a < 1 ? [1e3, "mb"] : [1, "b"];
  const v = fmt(value * scale, sig);
  return isNum(unc) && unc > 0 ? `${v} ± ${fmt(unc * scale, 2)}${NBSP}${unit}` : `${v}${NBSP}${unit}`;
}

/** Cross-section in barns, shown in mb or µb for small values. */
export function fmtSigma(b, sig = 4) {
  if (!isNum(b)) return DASH;
  const a = Math.abs(b);
  if (a !== 0 && a < 1e-6) return `${fmtSci(b, sig)}${NBSP}b`;
  if (a !== 0 && a < 1e-3) return `${fmt(b * 1e6, sig)}${NBSP}µb`;
  if (a !== 0 && a < 1) return `${fmt(b * 1e3, sig)}${NBSP}mb`;
  return `${fmt(b, sig)}${NBSP}b`;
}
