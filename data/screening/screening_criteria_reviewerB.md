## The task

You are screening records for a systematic review on ENTROPY- AND DIVERGENCE-BASED GOODNESS-OF-FIT (GoF) AND HYPOTHESIS TESTING (2022-2026). Judge each record from its title and abstract only.

INCLUSION CRITERIA (all must hold to include):
IC1. The paper proposes, studies, compares or applies a statistical test (goodness-of-fit, two-sample/homogeneity, independence, change-point or other hypothesis test) whose TEST STATISTIC is built from an entropy, extropy or divergence measure (e.g. Shannon/differential entropy, Renyi, Tsallis, Kullback-Leibler information/divergence, phi-/f-/power/density-power divergence, Jensen-Shannon, Hellinger, cumulative residual entropy, extropy) or from an estimator of such a measure.
IC2. The test is evaluated or used statistically: asymptotic theory, critical values, simulated size/power, or an application to data with a test decision.
IC3. Classical (non-quantum) probabilistic setting.

EXCLUSION CRITERIA (give the first that applies):
EC1. Distribution-modelling paper: proposes/studies a (new) distribution or family; entropy/divergence is only derived as a property, and fit is judged by generic tools (KS, AD, CvM, AIC, BIC) not built from entropy/divergence.
EC2. Quantum information: quantum hypothesis testing, quantum state/channel discrimination, quantum divergences.
EC3. Entropy/divergence used for another purpose (estimation, feature selection, model selection, complexity/uncertainty measure, privacy, information-theoretic bounds, machine-learning loss) with no test statistic built from it.
EC4. A test is present but it is not entropy/divergence based (entropy mentioned only incidentally).
EC5. Other (editorial, out-of-field, insufficient information).

HARD CASES: Information-theoretic papers on error exponents / Hoeffding- or Stein-type tests for classical distributions ARE included (IC1 holds) if a divergence-based test is studied. Robust tests based on density power divergence or Renyi pseudodistance ARE included. If, after reading, you remain unsure whether to include, include and set conf=low (records are excluded only when clearly out of scope).

FIELDS:
dec: include or exclude.
ec: the first exclusion code that applies (EC1-EC5), or none if included.
conf: high or low (your confidence in dec).
This is an independent second screening (Reviewer B): judge each record afresh from its own title and abstract.

## The fields

- "dec": one of "include", "exclude"
- "ec": one of "EC1", "EC2", "EC3", "EC4", "EC5", "none"
- "conf": one of "high", "low"
- "quote": four to ten words in a row, copied from the item, on which the answer rests; null where it rests on something that the item leaves out
