#!/usr/bin/env python3
"""
Bibliometric analysis pipeline for a systematic review on entropy- and
divergence-based goodness-of-fit (GoF) testing (Web of Science + Scopus).

What it does
------------
1. Parses a Web of Science plain-text export ("savedrecs.txt", Full Record)
   and a Scopus CSV export (all fields).
2. Removes internal WoS duplicates, matches WoS<->Scopus records by DOI and then
   by normalised title, and builds one merged, deduplicated record set.
3. Tags each record (regular expressions on title + abstract + keywords) with
   entropy/divergence families, test types, application domains and a
   title-based screening tier (A/B/C).
4. Computes descriptive bibliometrics (growth, citations, h/g index, Bradford,
   Lotka, countries/MCP, keywords, co-authorship network) and a few tests.
5. Writes tables (CSV + one Excel workbook), six figures (PNG) and a research
   gap table.

Usage
-----
    python entropy_gof_bibliometrics.py --wos savedrecs.txt --scopus scopus.csv --out results/

Requirements: Python >= 3.9, pandas, numpy, scipy, matplotlib, networkx,
openpyxl, wordcloud.   pip install pandas numpy scipy matplotlib networkx openpyxl wordcloud

Notes
-----
* Tags and tiers are a keyword heuristic, NOT a screening decision.
* Author names are normalised to "Surname I"; different people sharing a
  common surname + initial may be merged.
"""
from __future__ import annotations

import argparse
import difflib
import html
import itertools
import re
import unicodedata
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import networkx as nx
import numpy as np
import pandas as pd
from matplotlib.gridspec import GridSpec
from networkx.algorithms.community import greedy_modularity_communities
from scipy import stats
from scipy.optimize import minimize

REF_YEAR = 2026          # last publication year of the search window
YEARS = [2022, 2023, 2024, 2025, 2026]

# --------------------------------------------------------------------------
# Plot style (plain matplotlib)
# --------------------------------------------------------------------------
plt.rcParams.update({
    "font.size": 9, "axes.titlesize": 9, "axes.labelsize": 9,
    "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 8,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.titleweight": "normal", "axes.titlelocation": "left",
    "legend.frameon": False, "xtick.direction": "out", "ytick.direction": "out",
    "savefig.dpi": 400, "savefig.bbox": "tight", "pdf.fonttype": 42,
})


def panel_letter(ax, letter, dx=-0.18, dy=1.02):
    ax.text(dx, dy, letter, transform=ax.transAxes, fontsize=10,
            fontweight="bold", va="bottom", ha="left")


# --------------------------------------------------------------------------
# 1. Parsing
# --------------------------------------------------------------------------
def parse_wos(path: Path) -> list[dict]:
    """Parse a WoS plain-text (tagged) export into a list of {tag: [lines]}."""
    text = path.read_text(encoding="utf-8-sig")
    recs, cur, tag = [], {}, None
    for line in text.splitlines():
        if line.startswith("ER"):
            recs.append(cur)
            cur, tag = {}, None
            continue
        if line[:2] in ("FN", "VR", "EF"):
            continue
        if len(line) >= 3 and line[:2].strip() and line[2] == " ":
            tag = line[:2]
            cur.setdefault(tag, []).append(line[3:])
        elif line.startswith("   ") and tag:
            cur[tag].append(line[3:])
    return recs


def fix_entities(s: str) -> str:
    """Repair HTML entities, incl. ones split by spaces ('R & eacute;nyi')."""
    s = re.sub(r"\s+&\s+([a-z]+;)", r"&\1", str(s))
    s = re.sub(r"&\s+([a-z]+);", r"&\1;", s)
    return html.unescape(s)


def ascii_lower(t: str) -> str:
    return unicodedata.normalize("NFKD", str(t).lower()).encode("ascii", "ignore").decode()


def title_key(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", ascii_lower(t))


def wos_frame(recs: list[dict]) -> pd.DataFrame:
    j = lambda r, t: " ".join(r.get(t, [])).strip()
    return pd.DataFrame({
        "source_db": "WoS",
        "title": [j(r, "TI") for r in recs],
        "year": [int(j(r, "PY")) if j(r, "PY") else np.nan for r in recs],
        "journal": [j(r, "SO") for r in recs],
        "authors": ["; ".join(r.get("AU", [])) for r in recs],
        "doi": [j(r, "DI").lower() for r in recs],
        "cites": [int(j(r, "TC") or 0) for r in recs],
        "abstract": [j(r, "AB") for r in recs],
        "kw_author": [j(r, "DE") for r in recs],
        "kw_index": [j(r, "ID") for r in recs],
        "affil": [" | ".join(r.get("C1", [])) for r in recs],
        "doctype": [j(r, "DT") for r in recs],
        "nref": [int(j(r, "NR") or 0) for r in recs],
        "oa": [j(r, "OA") for r in recs],
    })


def scopus_frame(sc: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "source_db": "Scopus", "title": sc["Title"], "year": sc["Year"],
        "journal": sc["Source title"], "authors": sc["Authors"].fillna(""),
        "doi": sc["DOI"].fillna("").str.lower().str.strip(),
        "cites": sc["Cited by"].fillna(0).astype(int),
        "abstract": sc["Abstract"].fillna(""),
        "kw_author": sc["Author Keywords"].fillna(""),
        "kw_index": sc["Index Keywords"].fillna(""),
        "affil": sc["Affiliations"].fillna(""),
        "doctype": sc["Document Type"],
        "nref": sc["References"].fillna("").apply(lambda x: len([y for y in x.split(";") if y.strip()])),
        "oa": sc["Open Access"].fillna(""),
    })


# --------------------------------------------------------------------------
# 2. Deduplication and merge
# --------------------------------------------------------------------------
def merge(w: pd.DataFrame, s: pd.DataFrame):
    for d in (w, s):
        d["tkey"] = d["title"].map(title_key)
    n_wos_raw = len(w)
    w = w.drop_duplicates("tkey", keep="first").reset_index(drop=True)
    wd = {d: i for i, d in zip(w.index, w.doi) if d}
    wt = dict(zip(w.tkey, w.index))
    match = []
    for i, r in s.iterrows():
        if r.doi and r.doi in wd:
            match.append((i, wd[r.doi], "doi"))
        elif r.tkey in wt:
            match.append((i, wt[r.tkey], "title"))
        else:
            match.append((i, None, None))
    m = pd.DataFrame(match, columns=["si", "wi", "how"])
    sm = m.dropna(subset=["wi"]).set_index("wi")

    rows = []
    for i, r in w.iterrows():
        d = r.to_dict()
        d.update(in_wos=1, in_scopus=0, cites_wos=r.cites, cites_scopus=np.nan, affil_src="WoS")
        if i in sm.index:
            sr = s.loc[int(sm.loc[i, "si"])]
            d["in_scopus"] = 1
            d["cites_scopus"] = sr.cites
            d["cites"] = max(r.cites, sr.cites)
            if not d["kw_author"]:
                d["kw_author"] = sr.kw_author
            if not d["affil"]:
                d["affil"], d["affil_src"] = sr.affil, "Scopus"
            if not d["doi"]:
                d["doi"] = sr.doi
        rows.append(d)
    for i in m[m.wi.isna()].si:
        sr = s.loc[i].to_dict()
        sr.update(in_wos=0, in_scopus=1, cites_wos=np.nan, cites_scopus=sr["cites"], affil_src="Scopus")
        rows.append(sr)
    D = pd.DataFrame(rows)
    D["year"] = D.year.astype(int)
    D["coverage"] = np.select([(D.in_wos == 1) & (D.in_scopus == 1), D.in_wos == 1],
                              ["Both", "WoS only"], "Scopus only")

    # fuzzy check on the unmatched remainder (reported, not merged)
    wu = w[~w.index.isin(set(m.wi.dropna().astype(int)))]
    su = s.loc[m[m.wi.isna()].si]
    fuzzy = [(r.title, difflib.get_close_matches(r.tkey, wu.tkey.tolist(), n=1, cutoff=0.85))
             for _, r in su.iterrows()]
    fuzzy = [f for f in fuzzy if f[1]]

    prisma = pd.DataFrame({"Step": [
        "WoS records retrieved", "WoS internal duplicates removed", "WoS unique",
        "Scopus records retrieved", "Matched WoS-Scopus (DOI)", "Matched WoS-Scopus (title)",
        "Total overlap", "WoS only", "Scopus only", "Fuzzy-title near duplicates (>=0.85) left",
        "Unique records after deduplication"],
        "n": [n_wos_raw, n_wos_raw - len(w), len(w), len(s), int((m.how == "doi").sum()),
              int((m.how == "title").sum()), int(m.wi.notna().sum()),
              int((D.coverage == "WoS only").sum()), int((D.coverage == "Scopus only").sum()),
              len(fuzzy), len(D)]})
    return D, prisma


# --------------------------------------------------------------------------
# 3. Tagging
# --------------------------------------------------------------------------
FAM = {
    "KL divergence / relative entropy": r"kullback|\bkl[- ]divergence|relative entropy|\bkld\b",
    "Rényi entropy/divergence": r"renyi",
    "Shannon entropy": r"shannon",
    "φ/f-divergence & power divergence": r"phi-divergence|\bf-divergence|\bphi divergence|power divergence|cressie|density power divergence|csiszar",
    "Tsallis entropy": r"tsallis",
    "Spacing-based estimators (Vasicek etc.)": r"vasicek|ebrahimi|van es\b|\bspacings?\b|m-spacing",
    "Cumulative residual entropy / extropy": r"cumulative (?:residual |past )?entrop|extropy|cumulative residual",
    "Jensen–Shannon / Hellinger": r"jensen[- ]shannon|hellinger",
    "kNN / Kozachenko–Leonenko estimation": r"nearest[- ]neighbou?r|\bk-?nn\b|kozachenko|leonenko",
}
TEST = {
    "Normality": r"normality|test(?:s)? (?:of|for) (?:the )?normal",
    "Exponentiality": r"exponentiality|test(?:s)? (?:of|for) exponential",
    "Uniformity": r"uniformity",
    "Two-sample / homogeneity": r"two[- ]sample|homogeneity|k-sample",
    "Independence": r"independence test|test(?:s)? (?:of|for) independence",
    "Change / anomaly detection": r"change[- ]point|change detection|anomaly",
}
DOM = {
    "Quantum information": r"quantum",
    "Signal, radar & image processing": r"radar|\bsar\b|\bimages?\b|\bsignals?\b|spectrum sensing|polsar",
    "Reliability, lifetime & censoring": r"censor|lifetime|reliability|survival|accelerated life|hazard",
    "Machine learning & AI": r"machine learning|deep learning|neural network|classification|clustering|anomaly|intrusion",
    "Finance & economics": r"financ|stock|econom|market|portfolio|volatil",
    "Medicine, biology & health": r"medic|clinic|patient|\bgenes?\b|genom|cancer|covid|disease|epidemi|biolog",
    "Hydrology, climate & environment": r"rainfall|hydrolog|climat|environment|wind|flood|precipitation",
}
GAPQ = {
    "kNN / Kozachenko–Leonenko estimators": FAM["kNN / Kozachenko–Leonenko estimation"],
    "Multivariate / high-dimensional GoF": r"multivariate|high[- ]dimension|multinormal|bivariate",
    "High-dimensional (strict)": r"high[- ]dimension",
    "Copula / dependence structure": r"copula",
    "Time series / dependent data": r"time series|serial|autocorrelat|dependent data|stationary",
    "Censored / progressively censored data": r"censor",
    "Discrete / count data": r"discrete|count data|poisson|multinomial|categorical",
    "Fuzzy / imprecise data": r"fuzzy|imprecise|interval[- ]valued",
    "Bayesian entropy-based tests": r"bayes",
    "Neural / ML-based entropy-divergence estimators": r"neural|deep learning|variational|mine\b|machine learning",
    "Robust (density power / pseudodistance) tests": r"robust|density power|pseudodistance",
    "Bootstrap / critical values": r"bootstrap|critical value|critical point|permutation",
    "Tsallis-based GoF tests": r"tsallis",
    "Extropy / cumulative entropy tests": r"extropy|cumulative (?:residual |past )?entrop",
    "Software / R package / reproducibility": r"r package|\bsoftware\b|github|python|open[- ]source|reproducib",
    "Two-sample / homogeneity tests": TEST["Two-sample / homogeneity"],
    "Review / comparative overview studies": r"\breview\b|overview|comparative study|survey",
    "Power studies": r"power (?:study|comparison|analysis)|test power|empirical power|simulated power",
}


def tag(D: pd.DataFrame) -> pd.DataFrame:
    for col in ["title", "abstract", "kw_author", "kw_index"]:
        D[col] = D[col].fillna("").map(fix_entities)
    D["text"] = (D.title + " . " + D.abstract + " . " + D.kw_author + " . " + D.kw_index).map(ascii_lower)
    for k, p in {**FAM, **TEST, **DOM}.items():
        D[k] = D.text.str.contains(p, regex=True).astype(int)
    tl = D.title.map(ascii_lower)
    tt = tl.str.contains(r"\btest|goodness|hypothes", regex=True)
    te = tl.str.contains(r"entrop|divergen|extrop|kullback|renyi|tsallis|information measure|information[- ]theor", regex=True)
    nd = tl.str.contains(r"distribution|family|-g\b|generali[sz]ed|lindley|weibull|burr|xgamma|exponentiated|odd ", regex=True)
    D["tier"] = np.select([tt & te, nd & ~(tt & te)], ["A", "B"], "C")
    return D


# --------------------------------------------------------------------------
# 4. Countries, authors, keywords
# --------------------------------------------------------------------------
CMAP = {"peoples r china": "China", "china": "China", "hong kong": "China", "usa": "USA",
        "united states": "USA", "england": "United Kingdom", "scotland": "United Kingdom",
        "wales": "United Kingdom", "north ireland": "United Kingdom", "united kingdom": "United Kingdom",
        "u arab emirates": "United Arab Emirates", "united arab emirates": "United Arab Emirates",
        "turkiye": "Turkey", "türkiye": "Turkey", "turkey": "Turkey", "russia": "Russia",
        "russian federation": "Russia", "south korea": "South Korea", "korea": "South Korea",
        "republic of korea": "South Korea", "iran": "Iran", "islamic republic of iran": "Iran",
        "viet nam": "Vietnam", "vietnam": "Vietnam", "czech republic": "Czech Republic",
        "czechia": "Czech Republic", "taiwan": "Taiwan"}
US_STATE = re.compile(r"\b[A-Z]{2}\s*\d{5}")


def norm_country(c: str) -> str:
    c = c.strip().strip(".").strip()
    if re.search(r"\bUSA$", c) or US_STATE.search(c):
        return "USA"
    if c.lower() in CMAP:
        return CMAP[c.lower()]
    return c.title() if (c.isupper() or c.islower()) else c


def countries(aff: str, src: str) -> list[str]:
    if not isinstance(aff, str) or not aff:
        return []
    if src == "WoS":
        return [norm_country(re.sub(r"^\[.*?\]\s*", "", b).split(",")[-1]) for b in aff.split(" | ")]
    return [norm_country(b.split(",")[-1]) for b in aff.split(";") if b.strip()]


def norm_auth_wos(a: str) -> str:
    a = a.strip()
    if "," in a:
        last, ini = a.split(",", 1)
        ini = re.sub(r"[^A-Za-z]", "", ini)
        return f"{last.strip().title()} {ini[:1].upper()}"
    return a.title()


def norm_auth_scopus(a: str) -> str:
    a = a.strip()
    m = re.match(r"^(.*?)\s+((?:[A-Z][a-z]?\.-?\s*)+)$", a)
    return f"{m.group(1).strip().title()} {m.group(2)[0]}" if m else a.title()


KW_SYN = {"hypothesis test": "hypothesis testing", "testing": "hypothesis testing",
          "monte carlo simulations": "monte carlo simulation", "monte carlo": "monte carlo simulation",
          "goodness-of-fit": "goodness-of-fit test"}


def norm_kw(k: str) -> str:
    k = ascii_lower(k.strip())
    k = re.sub(r"[–—]", "-", k)
    k = re.sub(r"\s+", " ", k).strip(" .")
    k = k.replace("goodness of fit", "goodness-of-fit").replace("kullback leibler", "kullback-leibler")
    k = re.sub(r"^(kl divergence|kullback-leibler divergence \(kld\)|kld|kullback-leibler \(kl\) divergence|kl-divergence)$",
               "kullback-leibler divergence", k)
    k = re.sub(r"^(mle|maximum likelihood estimation \(mle\)|maximum likelihood)$", "maximum likelihood estimation", k)
    for a, b in [(r"tests$", "test"), (r"distributions$", "distribution"), (r"entropies$", "entropy"),
                 (r"estimators$", "estimator"), (r"divergences$", "divergence")]:
        k = re.sub(a, b, k)
    return KW_SYN.get(k, k)


def nice_journal(s: str) -> str:
    if not (s.isupper() or s == s.title()):
        return s
    s = s.title()
    for a, b in [("Ieee", "IEEE"), ("Aims", "AIMS"), (" And ", " and "), (" Of ", " of "), (" In ", " in "),
                 (" On ", " on "), (" For ", " for "), (" The ", " the "),
                 ("Communications in Statistics-", "Commun. Stat. – ")]:
        s = s.replace(a, b)
    return s


# --------------------------------------------------------------------------
# 5. Statistics
# --------------------------------------------------------------------------
def quasi_poisson_trend(years: np.ndarray, counts: np.ndarray):
    X = years - years.min()
    Y = counts
    nll = lambda b: -(Y * (b[0] + b[1] * X) - np.exp(b[0] + b[1] * X)).sum()
    res = minimize(nll, [np.log(Y.mean()), 0.1])
    mu = np.exp(res.x[0] + res.x[1] * X)
    info = np.array([[mu.sum(), (mu * X).sum()], [(mu * X).sum(), (mu * X * X).sum()]])
    se = np.sqrt(np.linalg.inv(info)[1, 1])
    disp = ((Y - mu) ** 2 / mu).sum() / (len(Y) - 2)
    se_q = se * np.sqrt(disp)
    df = len(Y) - 2
    tcrit = stats.t.ppf(0.975, df)
    p = 2 * stats.t.sf(abs(res.x[1] / se_q), df=df)
    return dict(irr=np.exp(res.x[1]), lo=np.exp(res.x[1] - tcrit * se_q),
                hi=np.exp(res.x[1] + tcrit * se_q), p=p, dispersion=disp)


def h_g_index(c: np.ndarray):
    c = np.sort(c)[::-1]
    h = int((c >= np.arange(1, len(c) + 1)).sum())
    g = int(max(k for k in range(1, len(c) + 1) if c[:k].sum() >= k * k))
    return h, g


# --------------------------------------------------------------------------
# 6. Main
# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wos", required=True, type=Path, help="WoS plain-text export (savedrecs.txt)")
    ap.add_argument("--scopus", required=True, type=Path, help="Scopus CSV export")
    ap.add_argument("--out", default=Path(__file__).resolve().parent / "output", type=Path)
    args = ap.parse_args()
    out = args.out
    (out / "figures").mkdir(parents=True, exist_ok=True)
    (out / "tables").mkdir(parents=True, exist_ok=True)

    # ---- load, merge, tag ----
    recs = parse_wos(args.wos)
    sc = pd.read_csv(args.scopus)
    D, prisma = merge(wos_frame(recs), scopus_frame(sc))
    D = tag(D)
    D["countries_all"] = [countries(a, s) for a, s in zip(D.affil, D.affil_src)]
    D["countries"] = D.countries_all.apply(lambda L: sorted(set(L)))
    D["fa_country"] = D.countries_all.apply(lambda L: L[0] if L else None)
    D["mcp"] = D.countries.str.len() > 1
    D["auth_list"] = [[norm_auth_wos(x) for x in str(a).split(";") if x.strip()] if iw == 1
                      else [norm_auth_scopus(x) for x in str(a).split(";") if x.strip()]
                      for a, iw in zip(D.authors, D.in_wos)]
    D["n_auth"] = D.auth_list.str.len()
    D["kw_list"] = D.kw_author.apply(lambda s: sorted({norm_kw(x) for x in s.split(";") if x.strip()}))
    D["cpy"] = D.cites / (REF_YEAR - D.year + 1)
    D["oa_flag"] = D.oa.fillna("").str.len() > 0
    print(prisma.to_string(index=False))

    # ---- descriptive indicators ----
    ac = Counter(x for L in D.auth_list for x in L)
    kc = Counter(k for L in D.kw_list for k in L)
    lot = pd.Series(Counter(ac.values())).sort_index()
    b_lotka = np.polyfit(np.log(lot.index.values), np.log(lot.values / lot.values.sum()), 1)[0]
    D["jkey"] = D.journal.str.upper().str.replace("&", "AND").str.replace(r"[^A-Z0-9]", "", regex=True)
    disp = D.groupby("jkey").apply(lambda g: (g[g.in_wos == 1].journal.iloc[0] if (g.in_wos == 1).any() else g.journal.iloc[0]))
    jc = D.jkey.value_counts()
    jc.index = [nice_journal(disp[k]) for k in jc.index]
    cum, tot = jc.cumsum(), jc.sum()
    z1, z2 = int((cum < tot / 3).sum() + 1), int((cum < 2 * tot / 3).sum() + 1)
    h, g = h_g_index(D.cites.values)
    yy = D[D.year.between(YEARS[0], YEARS[-1])].year.value_counts().sort_index()
    trend = quasi_poisson_trend(yy.index.values.astype(float), yy.values.astype(float))
    cagr = (yy.loc[YEARS[-1]] / yy.loc[YEARS[0]]) ** (1 / (len(YEARS) - 1)) - 1

    summ = pd.DataFrame([
        ("Timespan", f"{D.year.min()}–{D.year.max()}"), ("Unique documents", len(D)),
        ("Sources (journals)", len(jc)),
        ("Articles / Early access / Reviews", f"{(D.doctype == 'Article').sum()} / {(D.doctype == 'Article; Early Access').sum()} / {(D.doctype == 'Review').sum()}"),
        ("Annual growth (CAGR)", f"{cagr * 100:.1f}%"),
        ("Quasi-Poisson IRR per year (95% CI)", f"{trend['irr']:.2f} ({trend['lo']:.2f}–{trend['hi']:.2f}), p={trend['p']:.3f}"),
        ("Total citations (max of WoS/Scopus)", int(D.cites.sum())),
        ("Mean / median citations per doc", f"{D.cites.mean():.2f} / {D.cites.median():.0f}"),
        ("h-index / g-index of corpus", f"{h} / {g}"), ("Uncited documents", int((D.cites == 0).sum())),
        ("Unique authors", len(ac)), ("Authors per document (mean)", round(D.n_auth.mean(), 2)),
        ("Single-authored documents", int((D.n_auth == 1).sum())),
        ("International co-authorship (MCP share)", f"{D.mcp.mean() * 100:.1f}%"),
        ("Countries represented", len({c for L in D.countries for c in L})),
        ("Unique author keywords (normalised)", len(kc)),
        ("Mean references per document", round(D.nref.mean(), 1)),
        ("Open access share", f"{D.oa_flag.mean() * 100:.1f}%"),
        ("Lotka exponent (OLS log-log)", round(-b_lotka, 2)),
        ("Bradford core zone", f"{z1} journals -> {int(jc.iloc[:z1].sum())} records")],
        columns=["Indicator", "Value"])
    print(summ.to_string(index=False))

    # ---- statistical tests ----
    ov = D[(D.in_wos == 1) & (D.in_scopus == 1)]
    d_old = D[D.year <= REF_YEAR - 1]
    ct = pd.crosstab(D[D.year <= REF_YEAR].year, D[D.year <= REF_YEAR].tier)
    sp = stats.spearmanr(ov.cites_wos, ov.cites_scopus)
    wx = stats.wilcoxon(ov.cites_wos, ov.cites_scopus)
    chi = stats.chi2_contingency(ct)
    kw = stats.kruskal(*[g_.cpy for _, g_ in d_old.groupby("tier")])
    mw = stats.mannwhitneyu(d_old[d_old.mcp].cpy, d_old[~d_old.mcp].cpy)
    tests = pd.DataFrame([
        ("Trend in annual output", f"Quasi-Poisson (dispersion {trend['dispersion']:.2f})",
         f"IRR={trend['irr']:.2f}, 95% CI {trend['lo']:.2f}–{trend['hi']:.2f}", trend["p"]),
        ("WoS vs Scopus citation agreement", "Spearman", f"rho={sp.statistic:.2f} (n={len(ov)})", sp.pvalue),
        ("WoS vs Scopus citation level", "Wilcoxon signed-rank",
         f"mean {ov.cites_wos.mean():.2f} vs {ov.cites_scopus.mean():.2f}", wx.pvalue),
        ("Tier x year", "Chi-square", f"chi2={chi[0]:.2f}, df={chi[2]}", chi[1]),
        ("Citations/yr by tier (excl. last year)", "Kruskal-Wallis", f"H={kw.statistic:.2f}", kw.pvalue),
        ("Citations/yr MCP vs SCP (excl. last year)", "Mann-Whitney U", f"U={mw.statistic:.0f}", mw.pvalue)],
        columns=["Question", "Test", "Estimate", "p"])
    print(tests.to_string(index=False))

    # ---- tables ----
    fams = D[list(FAM)].sum().sort_values(ascending=False).index.tolist()
    M = D[D.year.isin(YEARS)].groupby("year")[fams].sum().T.reindex(columns=YEARS)
    F = D[fams].values
    C = F.T @ F
    cty = pd.DataFrame({"papers_any": pd.Series(Counter(c for L in D.countries for c in L))})
    fa = D.groupby("fa_country").agg(fa_papers=("title", "size"), MCP=("mcp", "sum"), cites=("cites", "sum"))
    fa["SCP"] = fa.fa_papers - fa.MCP
    cty = cty.join(fa, how="left").fillna(0).sort_values("papers_any", ascending=False)
    cty["MCP_ratio"] = (cty.MCP / cty.fa_papers.replace(0, np.nan)).round(2)

    A = D.tier == "A"
    gap = pd.DataFrame({
        "Topic": list(GAPQ),
        "All records": [int(D.text.str.contains(p, regex=True).sum()) for p in GAPQ.values()],
        "Tier-A records": [int(D[A].text.str.contains(p, regex=True).sum()) for p in GAPQ.values()],
        "% of mentions in last two years": [round(100 * D[D.text.str.contains(p, regex=True)].year.ge(REF_YEAR - 1).mean())
                                            for p in GAPQ.values()]})

    # co-authorship network
    G = nx.Graph()
    for L in D.auth_list:
        L = sorted(set(L))
        G.add_nodes_from(L)
        for a, b in itertools.combinations(L, 2):
            G.add_edge(a, b, weight=G[a][b]["weight"] + 1 if G.has_edge(a, b) else 1)
    btw = nx.betweenness_centrality(G)
    cent = pd.DataFrame({"Author": list(G), "Records": [ac[a] for a in G],
                         "Co-authors (degree)": [G.degree(a) for a in G],
                         "Link strength": [G.degree(a, weight="weight") for a in G],
                         "Betweenness": [round(btw[a], 4) for a in G]}).sort_values(
        ["Records", "Link strength"], ascending=False)
    H = G.subgraph([a for a in G if ac[a] >= 2]).copy()
    H.remove_nodes_from([n for n in list(H) if H.degree(n) == 0])
    comm = greedy_modularity_communities(H, weight="weight")
    net = pd.DataFrame([("Authors", G.number_of_nodes()), ("Links", G.number_of_edges()),
                        ("Density", round(nx.density(G), 4)), ("Components", nx.number_connected_components(G)),
                        ("Largest component", len(max(nx.connected_components(G), key=len))),
                        ("Drawn authors (>=2 records, >=1 such co-author)", H.number_of_nodes()),
                        ("Communities (greedy modularity)", len(comm))], columns=["Metric", "Value"])

    ann = D.groupby("year").agg(records=("title", "size"), total_citations=("cites", "sum"),
                                mean_citations=("cites", "mean"), tierA=("tier", lambda x: (x == "A").sum()),
                                tierB=("tier", lambda x: (x == "B").sum()), tierC=("tier", lambda x: (x == "C").sum())).round(2)
    sheets = {
        "PRISMA_identification": prisma, "Summary": summ, "Annual_production": ann.reset_index(),
        "Statistical_tests": tests,
        "Journals_Bradford": pd.DataFrame({"Journal": jc.index, "Records": jc.values}),
        "Top_authors": pd.DataFrame(ac.most_common(30), columns=["Author", "Records"]),
        "Lotka": pd.DataFrame({"Docs per author": lot.index, "Authors": lot.values}),
        "Countries": cty.reset_index().rename(columns={"index": "Country"}),
        "Keywords": pd.DataFrame(kc.most_common(60), columns=["Keyword", "Records"]),
        "Families_by_year": M.reset_index().rename(columns={"index": "Family"}),
        "Family_cooccurrence": pd.DataFrame(C, index=fams, columns=fams).reset_index(),
        "Gap_evidence": gap, "Coauthor_network": net, "Coauthor_centrality": cent,
        "Top_cited": D.sort_values("cites", ascending=False).head(25)[["title", "year", "journal", "doi", "cites", "tier"]],
        "TierA_candidates": D[A].sort_values("cites", ascending=False)[["title", "authors", "year", "journal", "doi", "cites"]],
    }
    with pd.ExcelWriter(out / "tables" / "bibliometric_tables.xlsx", engine="openpyxl") as xw:
        for nm, df in sheets.items():
            df.to_excel(xw, sheet_name=nm[:31], index=False)
            df.to_csv(out / "tables" / f"{nm}.csv", index=False)
    D.drop(columns=["text", "tkey", "jkey"]).to_csv(out / "tables" / "merged_deduplicated_records.csv", index=False)

    # ---- figures ----
    figdir = out / "figures"
    yrs_all = sorted(D.year.unique())
    xt = [str(y) + ("*" if y > REF_YEAR else "") for y in yrs_all]

    # Fig 1
    cov = pd.crosstab(D.year, D.coverage).reindex(yrs_all, fill_value=0)
    tier = pd.crosstab(D.year, D.tier).reindex(yrs_all, fill_value=0)
    COV = {"Both": "#4C6A92", "Scopus only": "#E1A140", "WoS only": "#7FB3A8"}
    TIER = {"A": "#B03A48", "B": "#9AA5B1", "C": "#D9DEE4"}
    lab = {"A": "A: entropy/divergence test in title", "B": "B: distribution-modelling title", "C": "C: other"}
    fig, axs = plt.subplots(1, 2, figsize=(7.2, 2.9))
    bot = np.zeros(len(yrs_all))
    for k in ["Both", "Scopus only", "WoS only"]:
        axs[0].bar(range(len(yrs_all)), cov.get(k, 0), bottom=bot, color=COV[k], label=k, width=0.7)
        bot += cov.get(k, pd.Series(0, index=yrs_all)).values
    for i, v in enumerate(bot):
        axs[0].text(i, v + 2, str(int(v)), ha="center", va="bottom", fontsize=7)
    axs[0].set_title("Annual output by database coverage")
    bot = np.zeros(len(yrs_all))
    for k in ["A", "B", "C"]:
        axs[1].bar(range(len(yrs_all)), tier[k], bottom=bot, color=TIER[k], label=lab[k], width=0.7,
                   edgecolor="white", linewidth=0.3)
        bot += tier[k].values
    axs[1].set_title("Title-based screening tiers per year")
    for ax in axs:
        ax.set_xticks(range(len(yrs_all)))
        ax.set_xticklabels(xt)
        ax.set_ylim(0, max(185, bot.max() * 1.4))
        ax.set_ylabel("Records")
        ax.legend(loc="upper left", handlelength=1)
    panel_letter(axs[0], "a"); panel_letter(axs[1], "b")
    fig.tight_layout(); fig.savefig(figdir / "fig1_annual_production.png"); plt.close(fig)

    # Fig 2
    short = {"IEEE Transactions on Geoscience and Remote Sensing": "IEEE Trans. Geosci. Remote Sens.",
             "IEEE Transactions on Information Theory": "IEEE Trans. Inf. Theory",
             "Commun. Stat. – Simulation and Computation": "Commun. Stat. – Simul. Comput.",
             "Commun. Stat. – Theory and Methods": "Commun. Stat. – Theory Methods",
             "Reliability: Theory and Applications": "Reliab. Theory Appl."}
    fig, axs = plt.subplots(1, 2, figsize=(7.2, 3.4))
    tj = jc.head(12)[::-1]
    axs[0].barh(range(len(tj)), tj.values, color="#4C6A92", height=0.7)
    axs[0].set_yticks(range(len(tj))); axs[0].set_yticklabels([short.get(i, i) for i in tj.index])
    for i, v in enumerate(tj.values):
        axs[0].text(v + 0.3, i, str(v), va="center", fontsize=7)
    axs[0].set_xlabel("Records"); axs[0].set_xlim(0, tj.max() * 1.15); axs[0].set_title("Top 12 journals")
    tc = cty.sort_values("fa_papers", ascending=False).head(15)[::-1]
    axs[1].barh(range(len(tc)), tc.SCP, color="#9AA5B1", height=0.7, label="Single-country (SCP)")
    axs[1].barh(range(len(tc)), tc.MCP, left=tc.SCP, color="#B03A48", height=0.7, label="Multi-country (MCP)")
    axs[1].set_yticks(range(len(tc))); axs[1].set_yticklabels(tc.index)
    for i, v in enumerate(tc.fa_papers):
        axs[1].text(v + 0.5, i, str(int(v)), va="center", fontsize=7)
    axs[1].set_xlim(0, tc.fa_papers.max() * 1.15)
    axs[1].set_xlabel("Records (first-listed affiliation)")
    axs[1].legend(loc="center right", handlelength=1, bbox_to_anchor=(1.0, 0.35))
    axs[1].set_title("Top 15 countries")
    fig.tight_layout(w_pad=1.5)
    panel_letter(axs[0], "a", dx=-0.62); panel_letter(axs[1], "b", dx=-0.3)
    fig.savefig(figdir / "fig2_journals_countries.png"); plt.close(fig)

    # Fig 3
    fshort = {"KL divergence / relative entropy": "KL / relative entropy", "Rényi entropy/divergence": "Rényi",
              "Shannon entropy": "Shannon", "φ/f-divergence & power divergence": "φ-/power divergence",
              "Tsallis entropy": "Tsallis", "Spacing-based estimators (Vasicek etc.)": "Spacing (Vasicek-type)",
              "Cumulative residual entropy / extropy": "Cum. residual / extropy",
              "Jensen–Shannon / Hellinger": "Jensen–Shannon / Hellinger",
              "kNN / Kozachenko–Leonenko estimation": "kNN / Kozachenko–Leonenko"}
    fig, axs = plt.subplots(1, 2, figsize=(7.2, 3.5), gridspec_kw={"width_ratios": [0.75, 1]})
    axs[0].imshow(M.values, cmap="Blues", aspect="auto")
    for i in range(M.shape[0]):
        for j in range(M.shape[1]):
            v = M.values[i, j]
            axs[0].text(j, i, int(v), ha="center", va="center", fontsize=7,
                        color="white" if v > M.values.max() * 0.55 else "black")
    axs[0].set_xticks(range(len(YEARS))); axs[0].set_xticklabels(YEARS)
    axs[0].set_yticks(range(len(fams))); axs[0].set_yticklabels([fshort[f] for f in fams])
    axs[0].set_title("Records per family and year")
    n = len(fams)
    Cm = np.ma.array(C, mask=np.triu(np.ones((n, n)), 1).astype(bool))
    axs[1].imshow(Cm, cmap="Purples", aspect="auto", norm=matplotlib.colors.LogNorm(vmin=1, vmax=C.max()))
    for i in range(n):
        for j in range(i + 1):
            axs[1].text(j, i, int(C[i, j]), ha="center", va="center", fontsize=7,
                        color="white" if C[i, j] > 40 else "black")
    axs[1].set_xticks(range(n)); axs[1].set_xticklabels([fshort[f] for f in fams], rotation=45, ha="right")
    axs[1].set_yticks(range(n)); axs[1].set_yticklabels([])
    axs[1].set_title("Families mentioned together")
    for ax in axs:
        for s in ax.spines.values():
            s.set_visible(False)
        ax.tick_params(length=0)
    fig.tight_layout(w_pad=0.8)
    panel_letter(axs[0], "a", dx=-0.75); panel_letter(axs[1], "b", dx=-0.05)
    fig.savefig(figdir / "fig3_entropy_families.png"); plt.close(fig)

    # Fig 4
    tk = pd.Series(dict(kc.most_common(20)))[::-1]
    tests_s = D[list(TEST)].sum().sort_values()
    doms = D[list(DOM)].sum().sort_values()
    fig = plt.figure(figsize=(7.2, 4.2))
    gs = GridSpec(2, 2, figure=fig, height_ratios=[6, 7])
    ax = fig.add_subplot(gs[:, 0])
    ax.barh(range(len(tk)), tk.values, color="#4C6A92", height=0.7)
    ax.set_yticks(range(len(tk))); ax.set_yticklabels(tk.index)
    for i, v in enumerate(tk.values):
        ax.text(v + 0.5, i, str(v), va="center", fontsize=7)
    ax.set_xlim(0, tk.max() * 1.18); ax.set_xlabel("Records"); ax.set_title("Top 20 author keywords")
    axb = fig.add_subplot(gs[0, 1])
    axb.barh(range(len(tests_s)), tests_s.values, color="#B03A48", height=0.7)
    axb.set_yticks(range(len(tests_s))); axb.set_yticklabels(tests_s.index)
    for i, v in enumerate(tests_s.values):
        axb.text(v + 0.4, i, str(int(v)), va="center", fontsize=7)
    axb.set_xlim(0, tests_s.max() * 1.3); axb.set_title("Test type")
    axc = fig.add_subplot(gs[1, 1])
    dl = [s.replace("Hydrology, climate & environment", "Climate & environment")
          .replace("Signal, radar & image processing", "Signal & image processing")
          .replace("Reliability, lifetime & censoring", "Reliability & lifetime") for s in doms.index]
    axc.barh(range(len(doms)), doms.values, color="#7FB3A8", height=0.7)
    axc.set_yticks(range(len(doms))); axc.set_yticklabels(dl)
    for i, v in enumerate(doms.values):
        axc.text(v + 1.5, i, str(int(v)), va="center", fontsize=7)
    axc.set_xlim(0, doms.max() * 1.18); axc.set_xlabel("Records"); axc.set_title("Application domain")
    fig.tight_layout(w_pad=1.0, h_pad=0.8)
    panel_letter(ax, "a", dx=-0.5, dy=1.01); panel_letter(axb, "b", dx=-0.5, dy=1.03)
    panel_letter(axc, "c", dx=-0.5, dy=1.03)
    fig.savefig(figdir / "fig4_keywords_topics.png"); plt.close(fig)

    # Fig 5: word cloud
    try:
        from wordcloud import WordCloud
        freq = {k: v for k, v in kc.items() if v >= 3 and re.search(r"[a-z]{3}", k)}
        cm = matplotlib.colormaps["viridis"]
        vmax = max(freq.values())

        def colf(word, **_):
            t = 0.15 + 0.65 * min(1, np.log(freq[word]) / np.log(vmax))
            r, g_, b_, _a = cm(t)
            return f"rgb({int(r * 255)},{int(g_ * 255)},{int(b_ * 255)})"

        wc = WordCloud(width=2160, height=1125, background_color="white", prefer_horizontal=1.0,
                       max_words=90, relative_scaling=0.45, min_font_size=30, max_font_size=170,
                       color_func=colf, random_state=3, margin=6, collocations=False).generate_from_frequencies(freq)
        fig, ax = plt.subplots(figsize=(7.2, 3.75))
        ax.imshow(wc, interpolation="bilinear"); ax.axis("off")
        fig.tight_layout(pad=0.1); fig.savefig(figdir / "fig5_keyword_wordcloud.png", dpi=300); plt.close(fig)
    except ImportError:
        print("wordcloud not installed: Figure 5 skipped (pip install wordcloud)")

    # Fig 6: co-authorship network
    cid = {n_: i for i, c in enumerate(comm) for n_ in c}
    pal = ["#4C6A92", "#B03A48", "#E1A140", "#3E7F72", "#7E5AA2", "#5B8DB8", "#C97B63", "#8C9A3B"]
    pos, ox, oy, rowh, W = {}, 0.0, 0.0, 0.0, 16
    for c in sorted(nx.connected_components(H), key=len, reverse=True):
        sg = H.subgraph(c)
        p = nx.kamada_kawai_layout(sg) if len(c) > 2 else {n_: (i, 0) for i, n_ in enumerate(sg)}
        arr = np.array(list(p.values()), dtype=float); arr -= arr.min(0)
        span = arr.max(0); span[span == 0] = 1
        arr = arr / span.max() * ((2.4 if len(c) > 10 else 1.6) * np.sqrt(len(c)) + 0.3)
        w_, h_ = arr.max(0)
        if ox + w_ > W:
            ox, oy, rowh = 0, oy - rowh, 0
        for n_, (x_, y_) in zip(p.keys(), arr):
            pos[n_] = (ox + x_, oy - y_)
        ox += w_ + 2.2; rowh = max(rowh, h_ + 1.4)
    fig, ax = plt.subplots(figsize=(7.2, 6.0))
    nx.draw_networkx_edges(H, pos, ax=ax, width=[0.5 + 0.8 * (H[u][v]["weight"] - 1) for u, v in H.edges()],
                           edge_color="#AEB6BF", alpha=0.8)
    nx.draw_networkx_nodes(H, pos, ax=ax, node_color=[pal[cid[n_]] if cid[n_] < 8 else "#C8CDD3" for n_ in H],
                           node_size=[18 + 14 * ac[n_] for n_ in H], linewidths=0.4, edgecolors="white")
    ax.set_axis_off(); ax.margins(0.05)
    ax.set_title("Co-authorship network (authors with >=2 records)")
    for k_ in (2, 5, 10, 17):
        ax.scatter([], [], s=18 + 14 * k_, color="#9AA5B1", label=str(k_))
    ax.legend(loc="lower right", labelspacing=1.1, fontsize=7, title="Records per author", title_fontsize=7)
    # greedy label placement avoiding overlaps
    fig.canvas.draw(); r = fig.canvas.get_renderer(); placed = []
    nb = [ax.transData.transform(pos[n_]) for n_ in H]
    offs = [(8, 0, "left", "center"), (-8, 0, "right", "center"), (0, 8, "center", "bottom"),
            (0, -8, "center", "top"), (8, 8, "left", "bottom"), (-8, 8, "right", "bottom"),
            (8, -8, "left", "top"), (-8, -8, "right", "top"), (14, 14, "left", "bottom"),
            (-14, -14, "right", "top"), (0, 16, "center", "bottom"), (0, -16, "center", "top")]
    for n_ in sorted([n_ for n_ in H if ac[n_] >= 4], key=lambda n_: -ac[n_]):
        best = None
        for dx, dy, ha, va in offs:
            t_ = ax.annotate(n_, pos[n_], xytext=(dx, dy), textcoords="offset points", ha=ha, va=va,
                             fontsize=7, zorder=6,
                             bbox=dict(boxstyle="round,pad=0.08", fc="white", ec="none", alpha=0.8))
            bb = t_.get_window_extent(r).expanded(1.04, 1.1)
            hits = sum(bb.overlaps(q) for q in placed) * 10 + sum(bb.contains(*q) for q in nb)
            if best is None or hits < best[0]:
                if best:
                    best[1].remove()
                best = (hits, t_, bb)
            else:
                t_.remove()
            if hits == 0:
                break
        placed.append(best[2])
    fig.tight_layout(); fig.savefig(figdir / "fig6_coauthorship_network.png", dpi=300); plt.close(fig)

    print(f"\nDone. Tables in {out / 'tables'}, figures in {figdir}")


if __name__ == "__main__":
    main()
