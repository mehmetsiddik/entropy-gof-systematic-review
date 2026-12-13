#!/usr/bin/env python3
"""
Agreement between the two independent title/abstract screenings
(Reviewer A and Reviewer B), as reported in Table 3 of the review.

Agreement is computed on the four random sets of 15 records (kappa_rounds.csv)
and on all records, with the measures of kappa_screening.py:
p_o, p_c, Cohen's kappa, kappa_nor = 2 p_o - 1, [kappa_min, kappa_max] and
the Landis & Koch label.

Usage:
  python src/screening_agreement.py --data data/screening --out results/tables
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kappa_screening import kappa_from_table, landis_koch  # noqa: E402


def agreement(A: pd.Series, B: pd.Series) -> dict:
    a_inc, b_inc = A.eq("include").values, B.eq("include").values
    k = kappa_from_table(int((a_inc & b_inc).sum()), int((a_inc & ~b_inc).sum()),
                         int((~a_inc & b_inc).sum()), int((~a_inc & ~b_inc).sum()))
    k["agreement"] = landis_koch(k["kappa"])
    return k


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/screening")
    ap.add_argument("--out", default="results/tables")
    a = ap.parse_args()
    d, out = Path(a.data), Path(a.out); out.mkdir(parents=True, exist_ok=True)
    A = pd.read_excel(d / "screening_results.xlsx", sheet_name="Screening")[["ID", "AI_decision"]]
    B = pd.read_csv(d / "screening_reviewerB.csv")[["ID", "dec"]]
    M = A.merge(B, on="ID")
    R = pd.read_csv(d / "kappa_rounds.csv")
    rows = []
    for r, g in R.groupby("round"):
        sub = M[M.ID.isin(g.ID)]
        rows.append({"set": f"Round {r}", **agreement(sub.AI_decision, sub.dec)})
    rows.append({"set": "All records", **agreement(M.AI_decision, M.dec)})
    res = pd.DataFrame(rows)[["set", "n", "a", "b", "c", "d", "p_o", "p_c", "kappa", "k_nor",
                              "k_min", "k_max", "agreement"]]
    res.to_csv(out / "kappa_results_AB.csv", index=False)
    print(res.round(3).to_string(index=False))
    print("disagreements:", int((M.AI_decision != M.dec).sum()))


if __name__ == "__main__":
    main()
