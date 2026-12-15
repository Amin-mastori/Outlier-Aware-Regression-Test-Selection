# Research Protocol

## Protocol Metadata

* Project: Outlier-Aware DBSCAN Regression Test Selection
* Version: 0.1
* Date: 2026-08-27
* Status: Draft — not frozen
* Researcher: Amin Mastourinejad

Any methodological change made after protocol freezing must be documented with its rationale, date, and expected effect.

## 1. Research Objective

The research evaluates whether explicitly preserving and prioritizing DBSCAN outliers can improve regression test selection under hard execution-time budgets without sacrificing general behavioral coverage.

## 2. Unit of Analysis

The provisional unit of analysis is a project revision associated with a software change and an available regression test suite.

Each observation must provide, or allow reconstruction of:

* a stable test identifier;
* a project and revision identifier;
* test execution duration;
* test verdict;
* covered program entities;
* changed program entities;
* historical test outcomes;
* fault-revealing ground truth.

## 3. Candidate Datasets

### Controlled real-fault evaluation

Defects4J 3.x is the primary candidate for controlled evaluation using reproducible real faults, buggy and fixed revisions, triggering tests, modified classes, and test execution facilities.

Pilot projects:

* Cli;
* Time;
* Jsoup;
* Lang.

The final project and fault sample will be determined after the extraction pilot and documented exclusion criteria.

### Continuous-integration history

A longitudinal continuous-integration dataset is required to evaluate failure frequency, failure recency, execution-time history, and test volatility. The replication package associated with the contextual test-case prioritization study is the initial candidate.

Candidate evidence, limitations, assigned evaluation roles, and acceptance
gates are maintained in the
[dataset feasibility audit](dataset_feasibility_audit.md).

Defects4J alone must not be presented as a flaky-test benchmark because flaky and broken tests are excluded by its maintainers.

## 4. Test Representation

For every test $t_i$, the representation contains:

* $cov_i$: sparse binary coverage vector;
* $ET_i$: robust execution-time estimate;
* $FH_i$: normalized historical failure signal;
* $RF_i$: failure-recency signal;
* $CI_i$: relevance to changed program entities.

Numerical features must be normalized using parameters estimated only from the training or validation history. The current revision outcome must never be used to build its own selection features.

## 5. Combined Distance

The provisional distance is:

```math
d(t_i,t_j)=
\alpha d_{\mathrm{Jaccard}}(cov_i,cov_j)
+
(1-\alpha)d_{\mathrm{numeric}}(meta_i,meta_j)
```

where:

* $0\leq\alpha\leq1$;
* Jaccard distance is used for sparse binary coverage;
* normalized root-mean-square distance is the primary numerical distance;
* $\alpha$ is selected using validation data only.

Candidate $\alpha$ values are initially:

```math
\{0.00,0.25,0.50,0.75,1.00\}
```

The printed expression $\alpha-1$ must not be used because it may produce a negative contribution. The correct coefficient is $1-\alpha$.

## 6. Clustering

The primary algorithm is DBSCAN using the combined precomputed distance.

Parameters:

* `eps`: initialized using a k-distance knee and refined on validation data;
* `min_samples`: evaluated over a predefined candidate grid;
* noise label: `-1`;
* input ordering: stable input order aligned with the supplied test-identifier sequence.

The implementation must report:

* number and size of clusters;
* number and proportion of outliers;
* clustering runtime;
* peak memory;
* parameter values;
* stability under parameter perturbation.

## 7. Cluster Representatives

The representative of each cluster is its medoid:

```math
medoid(C)=
\arg\min_{t_i\in C}
\frac{1}{|C|}
\sum_{t_j\in C} d(t_i,t_j)
```

Only clusters relevant to the current change are eligible during regression test selection.

## 8. Outlier Risk

DBSCAN outliers are structural candidates, not automatically removable noise.
A cluster label of `-1` must never, by itself, cause a test to be discarded.
Every DBSCAN outlier must receive an explicit score before budget-constrained
selection.

The primary intrinsic-risk score is:

```math
IR(t)=w_{FH}FH(t)+w_{RF}RF(t)+w_{CI}CI(t)
```

subject to:

```math
w_{FH},w_{RF},w_{CI}\geq 0
```

```math
w_{FH}+w_{RF}+w_{CI}=1
```

The cost-aware outlier-retention score required by the research design is:

```math
ORS^{cost}(t)=
w_{FH}FH(t)+
w_{RF}RF(t)+
w_{CI}CI(t)-
w_{EC}EC(t)
```

subject to:

```math
w_{FH},w_{RF},w_{CI},w_{EC}\geq 0
```

```math
w_{FH}+w_{RF}+w_{CI}+w_{EC}=1
```

Here, `EC` is normalized estimated execution cost derived exclusively from
pre-target observations. Observed target duration is evaluation-only and must
not affect selection.

The input components must be normalized using parameters fitted on training or
validation history. The raw cost-aware score may lie in `[-1, 1]`; any optional
monotonic rescaling must also be fitted without target outcomes.

The two formulations answer different questions:

1. `IR` measures intrinsic test risk while execution cost is handled only by
   the hard budget;
2. `ORS_cost` measures cost-penalized outlier retention utility and preserves
   the formulation emphasized in the thesis proposal.

Both variants are mandatory experimental conditions. The primary method will
be selected using validation data rather than target outcomes. Their comparison
will determine whether including cost inside the score causes useful
cost-awareness or undesirable double penalization.

The final selection must still satisfy:

```math
\sum_i ET_i x_i \leq B
```

Required outlier ablations include:

- risk-aware outlier retention;
- deletion of all DBSCAN outliers;
- retention of all outliers without scoring;
- intrinsic risk without execution cost;
- risk without failure history;
- risk without failure recency;
- risk without change impact.

Fixed thresholds such as 0.4 and 0.7 must not be used without calibration.
Continuous ranking is the default policy, and any categorical threshold must
be selected using validation data or a predefined distributional rule.

## 9. Budget-Constrained Selection

Candidate tests consist of:

* medoids of change-relevant clusters;
* risk-relevant DBSCAN outliers;
* optional additional tests that provide marginal coverage.

Provisional budget levels are:

```math
\{10\%,20\%,30\%,50\%,80\%\}
```

Two outlier-preservation policies will be considered:

1. an explicit outlier budget reservation;
2. unified value-aware selection under a single hard budget.

The policy used by the final method must be selected before final evaluation.

## 10. Baselines

Required classical baselines:

* random selection under the same budget;
* failure-history ranking;
* change-relevance ranking;
* greedy additional coverage;
* DBSCAN without special outlier management;
* agglomerative clustering with representative selection;
* HDBSCAN;
* budget-aware knapsack selection.

Later semantic baselines may include:

* TF-IDF representations;
* CodeBERT;
* GraphCodeBERT or UniXcoder;
* an explicitly versioned code-oriented language model.

All methods must receive the same candidate tests, time budget, available historical information, and fault ground truth.

## 11. Evaluation Metrics

Primary metrics:

* NAPFD;
* APFDc;
* fault-revealing test recall;
* time to first failure;
* early fault detection at 10% and 20% of the budget;
* selected execution-time ratio;
* online decision latency;
* offline preprocessing time;
* peak memory;
* outlier selection rate;
* rare-fault contribution of selected outliers.

The exact treatment of undetected faults in NAPFD and APFDc must be fixed and unit-tested before the final experiments.

## 12. Statistical Analysis

The provisional statistical plan includes:

* at least 30 runs for stochastic baselines;
* predefined random seeds;
* paired Wilcoxon signed-rank tests;
* Holm correction for multiple comparisons;
* an effect-size measure such as Vargha–Delaney $A_{12}$ or Cliff’s delta;
* bootstrap confidence intervals;
* per-project and pooled reporting;
* sensitivity analysis for $\alpha$, `eps`, `min_samples`, budget, and risk weights.

Statistical significance must not be reported without effect size and uncertainty.

## 13. Leakage Prevention

* Current-revision verdicts must not be used as selection inputs.
* Parameter tuning must use earlier revisions or a separate validation partition.
* Final test faults must not influence feature selection or thresholds.
* Any learned representation must be fitted without final evaluation labels.
* Language-model prompts must not contain triggering-test or fault-location ground truth.

## 14. Reproducibility Requirements

Every experiment must record:

* Git commit hash;
* dataset version and checksum;
* project and revision identifiers;
* Python and Java versions;
* dependency lockfile;
* configuration file;
* random seed;
* hardware and operating-system metadata;
* start and end timestamps;
* success, failure, timeout, and exclusion reason;
* raw and aggregated metrics.

Tables and figures used in the thesis or article must be generated from recorded experiment outputs rather than manually edited values.

## 15. Open Decisions Before Protocol Freezing

* final longitudinal dataset;
* final project and fault sample;
* coverage granularity;
* historical window size;
* failure-recency function;
* change-impact granularity;
* automatic `eps` strategy;
* final outlier-preservation policy;
* risk-weight selection procedure;
* exact statistical unit;
* treatment of flaky tests;
* scope of semantic and language-model comparisons.
