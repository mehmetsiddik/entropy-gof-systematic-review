#!/usr/bin/env python3
"""
Figure 8: entropy/divergence family x evidence-maturity level of the included
studies, with the study identifiers S1-S116 used in the review.

Methods
1. The included studies (decision = include) are numbered S1-S116 in order of
   publication year and first author's surname.
2. Evidence maturity is coded from the abstract: Level 1 no simulation and no
   real data; Level 2 simulation of size/power only; Level 3 real-data
   application only; Level 4 both.
3. Each cell counts the studies of a family at a level (a study with several
   families counts in each). Identifiers are printed when a cell holds at most
   six studies; * marks a low-confidence (provisional) inclusion.

Usage:
  python src/plot_gap_maturity.py --xlsx data/screening/screening_results.xlsx --out figures/
Also writes results/tables/study_ids.csv (S-identifier, ID, year, first author, level).
"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.colors as mcolors
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.patches import Rectangle

FAMS = ["KL", "Shannon", "phi_power", "CRE_extropy", "Renyi", "Tsallis", "JS_Hellinger", "other"]
FL = {"KL": "KL divergence", "Shannon": "Shannon entropy", "phi_power": "φ-/power divergence",
      "CRE_extropy": "CRE / extropy", "Renyi": "Rényi", "Tsallis": "Tsallis",
      "JS_Hellinger": "JS / Hellinger", "other": "Other measures"}
LV = ["L1", "L2", "L3", "L4"]
LL = {"L1": "Level 1: theory /\nproposal only", "L2": "Level 2: simulation\nof size or power",
      "L3": "Level 3: real-data\napplication only", "L4": "Level 4: simulation\n+ real-data application"}


def load_included(xlsx: Path) -> pd.DataFrame:
    S = pd.read_excel(xlsx, sheet_name="Screening")
    dec = S["Final_decision"].where(S["Final_decision"].notna(), S["AI_decision"]) \
        if "Final_decision" in S else S["AI_decision"]
    I = S[dec == "include"].copy()
    I["fam"] = I["AI_family"].fillna("").apply(lambda s: [x.strip() for x in s.split(",") if x.strip()])
    I["fa"] = I["authors"].fillna("").str.split(";").str[0].str.split(",").str[0].str.strip()
    I = I.sort_values(["year", "fa"]).reset_index(drop=True)
    I["S"] = ["S" + str(i + 1) for i in range(len(I))]
    p = I["AI_power_study"].eq("yes"); d = I["AI_real_data"].eq("yes")
    I["level"] = "L1"
    I.loc[p & ~d, "level"] = "L2"; I.loc[~p & d, "level"] = "L3"; I.loc[p & d, "level"] = "L4"
    return I


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", default="data/screening/screening_results.xlsx")
    ap.add_argument("--out", default="figures")
    ap.add_argument("--tables", default="results/tables")
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    I = load_included(Path(a.xlsx))
    tdir = Path(a.tables); tdir.mkdir(parents=True, exist_ok=True)
    I[["S", "ID", "year", "fa", "AI_confidence", "level"]].rename(columns={"fa": "first_author"}) \
        .to_csv(tdir / "study_ids.csv", index=False)
    tab = pd.DataFrame({L: [int(((I.level == L) & I.fam.apply(lambda x: f in x)).sum()) for f in FAMS]
                        for L in LV}, index=FAMS)
    print(I.level.value_counts().sort_index().to_dict()); print(tab)

    def ids(f, L):
        sub = I[(I.level == L) & I.fam.apply(lambda x: f in x)]
        return [s + ("*" if c == "low" else "") for s, c in zip(sub.S, sub.AI_confidence)]

    plt.rcParams.update({"font.size": 9, "savefig.bbox": "tight"})
    cmap = mcolors.LinearSegmentedColormap.from_list("b", ["#DCE6F2", "#2F5F95"])
    vmax = tab.values.max()
    W, Hh, gx, gy = 1.0, 0.86, 0.06, 0.10
    fig, ax = plt.subplots(figsize=(6.3, 5.0))
    for i, f in enumerate(FAMS):
        y = len(FAMS) - 1 - i
        ax.text(-0.08, y * (Hh + gy) + Hh / 2, FL[f], ha="right", va="center", fontsize=8)
        for j, L in enumerate(LV):
            n = tab.loc[f, L]; x = j * (W + gx)
            col = "#EEF1F4" if n == 0 else cmap(0.15 + 0.85 * n / vmax)
            ax.add_patch(Rectangle((x, y * (Hh + gy)), W, Hh, fc=col, ec="white", lw=0))
            tc = "white" if n > vmax * 0.45 else "#1F2D3D"
            if n == 0:
                ax.text(x + W / 2, y * (Hh + gy) + Hh / 2, "gap", ha="center", va="center",
                        fontsize=7, color="#8A96A3", style="italic")
                continue
            L_ = ids(f, L)
            if len(L_) <= 4: s = ", ".join(L_)
            elif len(L_) <= 6: s = ", ".join(L_[:3]) + ",\n" + ", ".join(L_[3:])
            else: s = "see Appendix A"
            two = "\n" in s
            ax.text(x + W / 2, y * (Hh + gy) + Hh * (0.74 if two else 0.66), str(n), ha="center",
                    va="center", fontsize=9, fontweight="bold", color=tc)
            ax.text(x + W / 2, y * (Hh + gy) + Hh * (0.32 if two else 0.27), s, ha="center",
                    va="center", fontsize=7, color=tc, linespacing=1.0)
    for j, L in enumerate(LV):
        ax.text(j * (W + gx) + W / 2, len(FAMS) * (Hh + gy) + 0.05, LL[L], ha="center", va="bottom",
                fontsize=7.5, color="#3A4654")
    ax.set_xlim(-0.02, 4 * (W + gx)); ax.axis("off")
    ax.text(2 * (W + gx) - gx / 2, -0.32, "Evidence maturity level  (* = provisional inclusion)",
            ha="center", va="center", fontsize=8, color="#3A4654")
    ax.set_ylim(-0.5, len(FAMS) * (Hh + gy) + 0.55)
    fig.savefig(out / "fig8_gap_maturity.png", dpi=400); plt.close(fig)


if __name__ == "__main__":
    main()
