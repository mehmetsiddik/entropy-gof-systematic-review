#!/usr/bin/env python3
"""
Recompute the screening outcome and the synthesis tables/figure of the review
from screening_results.xlsx.

For every record the decision used is `Final_decision` when the reviewers have
filled it in, otherwise the provisional `AI_decision` (Reviewer A). Run it again
after the human screening to update all counts in the manuscript.

Outputs (in --out):
  screening_counts.csv        PRISMA screening counts by exclusion criterion
  characteristics.csv         coded characteristics of the included studies
  family_by_problem.csv       family x test-problem matrix
  fig7_included_family_problem.png

Usage:
  python synthesis_from_screening.py --xlsx screening_results.xlsx --out synthesis/
Requires pandas, numpy, matplotlib, openpyxl.
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

FAMS = ["KL", "Shannon", "phi_power", "CRE_extropy", "Renyi", "Tsallis", "JS_Hellinger", "other"]
FL = {"KL": "KL divergence", "Shannon": "Shannon entropy", "phi_power": "φ-/power divergence",
      "CRE_extropy": "CRE / extropy", "Renyi": "Rényi", "Tsallis": "Tsallis", "JS_Hellinger": "JS / Hellinger",
      "other": "Other"}
PROBS = ["other_GoF", "exponentiality", "normality", "uniformity", "two_sample", "independence",
         "change_detection", "other"]
PL = {"other_GoF": "GoF, other family", "exponentiality": "Exponentiality", "normality": "Normality",
      "uniformity": "Uniformity", "two_sample": "Two-sample", "independence": "Independence",
      "change_detection": "Change detection", "other": "Other test"}
DATA = ["complete", "multivariate", "censored", "discrete", "time_series", "fuzzy", "other"]
EST = ["empirical", "parametric", "kernel", "spacing", "kNN", "other", "not_stated"]

plt.rcParams.update({"font.size": 9, "axes.titlesize": 9, "xtick.labelsize": 7, "ytick.labelsize": 7,
                     "legend.fontsize": 8, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.titlelocation": "left", "legend.frameon": False, "savefig.bbox": "tight"})


def split(v) -> list[str]:
    return [x.strip() for x in str(v).split(",") if x.strip() and str(v) != "nan"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--xlsx", default="screening_results.xlsx")
    ap.add_argument("--out", default="synthesis")
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)

    S = pd.read_excel(a.xlsx, sheet_name="Screening")
    fin = S["Final_decision"].astype(str).str.strip().str.lower()
    S["decision"] = np.where(fin.isin(["include", "exclude"]), fin, S["AI_decision"])
    S["source"] = np.where(fin.isin(["include", "exclude"]), "reviewers", "AI (provisional)")
    for c in ["AI_family", "AI_test_problem", "AI_data_setting"]:
        S[c] = S[c].apply(split)

    ex = S[S.decision == "exclude"]
    I = S[S.decision == "include"]
    counts = pd.DataFrame(
        [("Screened", len(S)), ("Excluded", len(ex))]
        + [(f"  {k}", int((ex.AI_criterion == k).sum())) for k in ["EC1", "EC2", "EC3", "EC4", "EC5"]]
        + [("Included", len(I)), ("  decided by reviewers", int((I.source == "reviewers").sum())),
           ("  provisional (AI only)", int((I.source != "reviewers").sum()))], columns=["Step", "n"])
    counts.to_csv(out / "screening_counts.csv", index=False)
    print(counts.to_string(index=False))

    rows = []
    for name, col, cats, is_list in [("Family", "AI_family", FAMS, True), ("Test problem", "AI_test_problem", PROBS, True),
                                     ("Data setting", "AI_data_setting", DATA, True), ("Estimator", "AI_estimator", EST, False),
                                     ("Power study", "AI_power_study", ["yes", "no", "unclear"], False),
                                     ("Real data", "AI_real_data", ["yes", "no"], False)]:
        for c in cats:
            n = sum(c in L for L in I[col]) if is_list else int((I[col] == c).sum())
            rows.append((name, c, n, round(100 * n / max(len(I), 1), 1)))
    pd.DataFrame(rows, columns=["Field", "Category", "n", "percent"]).to_csv(out / "characteristics.csv", index=False)

    M = np.zeros((len(FAMS), len(PROBS)), int)
    for _, r in I.iterrows():
        for f in r.AI_family:
            for p in r.AI_test_problem:
                if f in FAMS and p in PROBS:
                    M[FAMS.index(f), PROBS.index(p)] += 1
    pd.DataFrame(M, index=FAMS, columns=PROBS).to_csv(out / "family_by_problem.csv")

    fig, axs = plt.subplots(1, 2, figsize=(6.95, 3.3), gridspec_kw={"width_ratios": [1.55, 1]})
    ax = axs[0]
    ax.imshow(M, cmap="Blues", aspect="auto")
    for i in range(M.shape[0]):
        for j in range(M.shape[1]):
            v = M[i, j]
            ax.text(j, i, v, ha="center", va="center", fontsize=7,
                    color="white" if v > M.max() * 0.55 else ("#9AA5B1" if v == 0 else "black"))
    ax.set_xticks(range(len(PROBS))); ax.set_xticklabels([PL[p] for p in PROBS], rotation=40, ha="right")
    ax.set_yticks(range(len(FAMS))); ax.set_yticklabels([FL[f] for f in FAMS])
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(length=0); ax.set_title(f"Family × test problem (n = {len(I)})")
    ax = axs[1]
    yrs = sorted(I.year.unique())
    hi = [((I.year == y) & (I.AI_confidence == "high")).sum() for y in yrs]
    lo = [((I.year == y) & (I.AI_confidence != "high")).sum() for y in yrs]
    ax.bar(range(len(yrs)), hi, color="#4C6A92", width=0.7, label="High confidence")
    ax.bar(range(len(yrs)), lo, bottom=hi, color="#AFC0D6", width=0.7, label="Low confidence")
    for i, (h, l) in enumerate(zip(hi, lo)):
        ax.text(i, h + l + 0.8, str(h + l), ha="center", fontsize=7)
    ax.set_xticks(range(len(yrs))); ax.set_xticklabels(yrs); ax.set_ylabel("Included studies")
    ax.set_ylim(0, max(np.add(hi, lo)) * 1.3); ax.legend(loc="upper left", handlelength=1)
    ax.set_title("Included studies per year")
    fig.tight_layout(w_pad=1.5)
    fig.savefig(out / "fig7_included_family_problem.png", dpi=400)
    print(f"written to {out}")


if __name__ == "__main__":
    main()
