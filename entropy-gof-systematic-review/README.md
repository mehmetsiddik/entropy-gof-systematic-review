# Entropy- and divergence-based goodness-of-fit and hypothesis testing: a systematic review (2022–2026)

Data, code, figures and tables for a systematic literature review of goodness-of-fit (GoF) and
hypothesis tests built on entropy and divergence measures (Shannon, Rényi, Tsallis,
Kullback–Leibler, φ-/power divergences, cumulative residual entropy and extropy, and
k-nearest-neighbour entropy estimators). Records were retrieved from Web of Science and Scopus for
2022–2026 and screened following PRISMA 2020.

> **Status:** the accompanying manuscript is in preparation and has not yet been published.
> A citation will be added here once it is available.

**Author:** Mehmet Sıddık Çadırcı, Department of Statistics, Faculty of Science,
Sivas Cumhuriyet University, Sivas, Türkiye

## Repository structure

```
├── data/
│   ├── records_deduplicated.csv        # 381 records after deduplication (metadata, no abstracts)
│   └── screening/
│       ├── screening_results.xlsx      # Reviewer A decisions + coded study characteristics
│       ├── screening_reviewerA.csv     # same as the 'Screening' sheet, as CSV
│       ├── screening_reviewerB.csv     # independent second screening (Reviewer B)
│       ├── screening_A_vs_B.csv        # record-by-record comparison of the two screenings
│       ├── kappa_rounds.csv            # the four random sets of 15 records used for Table 3
│       ├── screening_criteria_reviewerA.md
│       └── screening_criteria_reviewerB.md
├── figures/                            # figures of the manuscript (PNG, 300–400 dpi)
├── results/
│   └── tables/                         # bibliometric and synthesis tables
├── src/                                # Python scripts
├── requirements.txt
└── README.md
```

### Figures

| File | Content |
|---|---|
| `fig1_annual_production.png` | Annual number of records, 2022–2026 |
| `fig2_journals_countries.png` | Most productive journals and countries |
| `fig5_keyword_wordcloud.png` | Author keywords |
| `fig6_coauthorship_network.png` | Co-authorship network |
| `fig7_included_family_problem.png` | Entropy/divergence family × testing problem of the included studies |
| `fig8_gap_maturity.png` | Family × evidence-maturity level, with study identifiers S1–S116 |

### Tables (`results/tables/`)

| File | Content |
|---|---|
| `bibliometric_tables.xlsx` | Identification counts, summary, annual production, trend tests, Bradford zones, authors, Lotka, countries, keywords, family co-occurrence, top-cited records, co-authorship network |
| `coauthorship_centrality.csv` | Degree, link strength and betweenness of the most connected authors |
| `research_gaps_table.csv` | Research gaps identified in the bibliometric analysis |
| `screening_counts.csv` | Screening outcome by exclusion criterion (PRISMA counts) |
| `characteristics.csv` | Coded characteristics of the included studies |
| `family_by_problem.csv` | Family × testing-problem matrix |
| `kappa_results_AB.csv` | Agreement between the two screenings (Table 3) |
| `study_ids.csv` | Study identifiers S1–S116 with year, first author and evidence-maturity level |

## Data dictionary

**`records_deduplicated.csv`** — `ID` (record identifier used throughout), `title`, `authors`,
`year`, `journal`, `doi`, `cites` (citation count at export), `coverage` (WoS, Scopus or both),
`tier` (title-based heuristic, A/B/C), followed by 0/1 indicator columns for entropy/divergence
families, testing problems and application domains (keyword tagging of title, abstract and
keywords).

**`screening_results.xlsx` / `screening_reviewerA.csv`** — first screening (Reviewer A):
`AI_decision` (include/exclude), `AI_criterion` (EC1–EC5 or none), `AI_confidence` (high/low),
and, for included records, the coded `AI_family`, `AI_estimator`, `AI_test_problem`,
`AI_data_setting`, `AI_power_study`, `AI_real_data`, `AI_competitors`, `AI_main_finding` and a short
`AI_supporting_quote` from the abstract. `Final_decision` is left empty; if filled, the scripts
use it in place of `AI_decision`.

**`screening_reviewerB.csv`** — second screening: `dec`, `ec`, `conf`, `quote`.

Exclusion criteria: EC1 distribution-modelling study (entropy only derived as a property);
EC2 quantum information; EC3 entropy/divergence used for another purpose; EC4 test not
entropy/divergence based; EC5 other. The full criteria are in `data/screening/`.

## Reproducing the results

```bash
pip install -r requirements.txt

# Agreement between the two screenings (Table 3)
python src/screening_agreement.py --data data/screening --out results/tables

# Screening counts, characteristics of the included studies and Figure 7
python src/synthesis_from_screening.py --xlsx data/screening/screening_results.xlsx --out results/tables

# Figure 8 and the study identifiers S1–S116
python src/plot_gap_maturity.py --xlsx data/screening/screening_results.xlsx --out figures --tables results/tables

# Kappa functions: self-test against the worked example of Pérez et al. (2020)
python src/kappa_screening.py --selftest
```

The bibliometric analysis (deduplication, Figures 1, 2, 5 and 6, `bibliometric_tables.xlsx`)
starts from the raw database exports:

```bash
python src/entropy_gof_bibliometrics.py --wos data/raw/savedrecs.txt --scopus data/raw/scopus.csv --out results/
```

The raw Web of Science and Scopus exports are not included because they are subject to the
licence terms of Clarivate and Elsevier; for the same reason abstracts are omitted from the shared
records. The exports can be reproduced from the databases with the search strings below.

## Search strings

**Web of Science Core Collection (Advanced Search):**

```
TS=("entropy-based" OR "divergence-based" OR "Shannon entropy" OR "Tsallis entropy"
    OR "Renyi entropy" OR "Rényi entropy" OR "Kullback-Leibler" OR "KL divergence"
    OR "relative entropy" OR "nearest neighbo$r entropy" OR "kNN entropy"
    OR "k-NN entropy" OR "Kozachenko-Leonenko" OR "entropy estimat*" OR "phi-divergence")
AND
TS=("goodness-of-fit" OR "goodness of fit" OR "normality test*" OR "test* of normality"
    OR "test* for normality" OR "test* of uniformity" OR "test* for uniformity"
    OR "two-sample test*" OR "divergence-based test*" OR "entropy test*"
    OR "test statistic*" OR "hypothesis test*")
AND PY=(2022-2026) AND DT=(Article OR Review) AND LA=(English)
```

**Scopus (Advanced Document Search):**

```
TITLE-ABS-KEY("entropy-based" OR "divergence-based" OR "Shannon entropy"
    OR "Tsallis entropy" OR "Renyi entropy" OR "Rényi entropy" OR "Kullback-Leibler"
    OR "KL divergence" OR "relative entropy" OR "nearest neighbo*r entropy"
    OR "kNN entropy" OR "k-NN entropy" OR "Kozachenko-Leonenko" OR "entropy estimat*"
    OR "phi-divergence")
AND
TITLE-ABS-KEY("goodness-of-fit" OR "goodness of fit" OR "normality test*"
    OR "test* of normality" OR "test* for normality" OR "test* of uniformity"
    OR "test* for uniformity" OR "two-sample test*" OR "divergence-based test*"
    OR "entropy test*" OR "test statistic*" OR "hypothesis test*")
AND PUBYEAR > 2021 AND PUBYEAR < 2027 AND DOCTYPE(ar OR re) AND LANGUAGE(english)
```

## Screening

Titles and abstracts were screened twice, independently, with an AI language model (Claude,
Anthropic) under the criteria in `data/screening/`. The two screenings agreed on 372 of 381
records (Cohen's κ = 0.945). Because both screenings used the same model, this agreement measures
the consistency of the AI screening and is not a substitute for agreement between human reviewers.
The analysis scripts were written with the assistance of the same model.

## Contact

Mehmet Sıddık Çadırcı — msidddikcadirci@cumhuriyet.edu.tr
