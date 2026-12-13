#!/usr/bin/env python3
"""
Inter-rater agreement for the study-selection stage of the systematic review
(iterative procedure of Pérez et al., 2020, J. Syst. Softw. 168:110657).

Procedure
---------
Phase 1: two reviewers independently screen the same random set of 15 records
(one sheet per round in kappa_form.xlsx). After each round Cohen's kappa is
computed; if kappa <= 0.80 the reviewers discuss disagreements, refine the
inclusion/exclusion criteria and screen the next round. Phase 2 starts once
kappa > 0.80: the remaining records are split between the reviewers.

For every round the script reports the observed agreement p_o, the chance
agreement p_c, Cohen's kappa, the prevalence-balanced kappa k_nor = 2 p_o - 1,
and the minimum and maximum kappa attainable for the observed p_o over all
2x2 tables (computed numerically), together with the asymmetry indices
SD (disagreements), SA (agreements) and the prevalences P++ and P--.
A large gap between kappa and p_o signals the first kappa paradox
(Feinstein & Cicchetti, 1990).

Usage
-----
    python kappa_screening.py --form kappa_form.xlsx --out kappa_results.csv
    python kappa_screening.py --selftest     # reproduces the worked example
"""
from __future__ import annotations

import argparse
from itertools import product

import numpy as np
import pandas as pd

YES = {"include", "i", "yes", "y", "1", "dahil", "evet"}
NO = {"exclude", "e", "no", "n", "0", "hariç", "haric", "hayir", "hayır"}


def _norm(v) -> str | None:
    s = str(v).strip().lower()
    if s in YES:
        return "include"
    if s in NO:
        return "exclude"
    return None


def table_2x2(r1, r2):
    """a = both include, b = R1 exclude & R2 include, c = R1 include & R2 exclude, d = both exclude."""
    a = sum(x == "include" and y == "include" for x, y in zip(r1, r2))
    b = sum(x == "exclude" and y == "include" for x, y in zip(r1, r2))
    c = sum(x == "include" and y == "exclude" for x, y in zip(r1, r2))
    d = sum(x == "exclude" and y == "exclude" for x, y in zip(r1, r2))
    return a, b, c, d


def kappa_from_table(a, b, c, d) -> dict:
    n = a + b + c + d
    pa, pb, pc_, pd_ = a / n, b / n, c / n, d / n
    po = pa + pd_
    # marginals: R1 include = a + c, R2 include = a + b
    pe = (pa + pc_) * (pa + pb) + (pb + pd_) * (pc_ + pd_)
    k = (po - pe) / (1 - pe) if pe < 1 else np.nan
    kmin, kmax = kappa_range(po)
    return dict(n=n, a=a, b=b, c=c, d=d, p_o=po, p_c=pe, kappa=k,
                k_nor=2 * po - 1, k_min=kmin, k_max=kmax,
                SD=(pb - pc_) / (1 - po) if po < 1 else np.nan,
                SA=(pa - pd_) / po if po > 0 else np.nan,
                P_pp=pa, P_mm=pd_)


def kappa_range(po: float, grid: int = 400):
    """Min and max of Cohen's kappa over all 2x2 proportion tables with agreement p_o."""
    if po >= 1:
        return 1.0, 1.0
    best_lo, best_hi = np.inf, -np.inf
    g = np.linspace(0, 1, grid + 1)
    for s, t in product(g, g):
        pa, pd_ = s * po, (1 - s) * po
        pb, pc_ = t * (1 - po), (1 - t) * (1 - po)
        pe = (pa + pc_) * (pa + pb) + (pb + pd_) * (pc_ + pd_)
        if pe >= 1:
            continue
        k = (po - pe) / (1 - pe)
        best_lo, best_hi = min(best_lo, k), max(best_hi, k)
    return best_lo, best_hi


def landis_koch(k: float) -> str:
    if np.isnan(k):
        return "n/a"
    for lim, lab in [(0, "Poor"), (0.20, "Slight"), (0.40, "Fair"), (0.60, "Moderate"),
                     (0.80, "Substantial"), (1.00, "Almost perfect")]:
        if k <= lim + 1e-12:
            return lab
    return "Almost perfect"


def rounds_from_form(path) -> pd.DataFrame:
    xl = pd.ExcelFile(path)
    rows = []
    for sh in [s for s in xl.sheet_names if s.lower().startswith("round")]:
        df = xl.parse(sh)
        r1 = df["Reviewer1_decision"].map(_norm)
        r2 = df["Reviewer2_decision"].map(_norm)
        ok = r1.notna() & r2.notna()
        if ok.sum() == 0:
            continue
        res = kappa_from_table(*table_2x2(r1[ok], r2[ok]))
        res.update(round=sh, missing=int((~ok).sum()), agreement=landis_koch(res["kappa"]),
                   next_step="Phase 2 (single review)" if res["kappa"] > 0.80 else "Discuss, refine IC/EC, new round")
        rows.append(res)
    return pd.DataFrame(rows)


def selftest():
    # Worked example of Pérez et al. (2020), Table 3: a=1, b=1, c=1, d=7 -> p_o=0.8, p_c=0.68, kappa=0.375
    r = kappa_from_table(1, 1, 1, 7)
    assert abs(r["p_o"] - 0.8) < 1e-12 and abs(r["p_c"] - 0.68) < 1e-12 and abs(r["kappa"] - 0.375) < 1e-12
    print({k: round(v, 3) if isinstance(v, float) else v for k, v in r.items()})
    print("selftest passed")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--form", help="filled kappa_form.xlsx")
    ap.add_argument("--out", default="kappa_results.csv")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest or not a.form:
        selftest()
    else:
        res = rounds_from_form(a.form)
        res.to_csv(a.out, index=False)
        print(res.round(3).to_string(index=False))
