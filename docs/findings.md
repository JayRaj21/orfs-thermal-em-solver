# Findings

Results, evidence strength, limits and open items for
[orfs-thermal-em-solver](../README.md). Commands are in [usage.md](usage.md); the dated
record is [DESIGN_RUNS.md](DESIGN_RUNS.md), newest first. Later entries correct earlier
ones. Start with "2026-11-30 — Current state" (it has a "Do not quote" list), then the
newer entries above it. The top of that file is out of date, and older entries use the
paths from before the extraction (`util/ml/congestion/...`).

## What this is

Three research tracks on designs routed with OpenROAD-flow-scripts (ORFS):

- **Thermal prediction.** Can a small model predict the heat map that the
  HotSpot simulator would give for a placed design?
- **IR-drop prediction.** IR drop is the voltage lost in the power grid. Can a
  model predict where it is worst?
- **Electromigration (EM) screening.** EM is the slow wear of metal that carries
  high current density (current per cross-section area, J). Which power-grid
  wires and vias are the most stressed?

There is also earlier congestion (routing crowding) work, and a placement
feedback loop that failed its test and was never built. On top of the EM track sit
a fix-advice report and a fix-trial judge (see [usage.md](usage.md)).

**What this is not.** It is not signoff. It gives no lifetimes. Nothing was
compared with a measured chip. Thermal and IR-drop labels come from simulators
(HotSpot, and OpenROAD's PDNSim). The thermal models predict relative patterns,
not temperatures in degrees.

**You cannot run the demo from git alone.** The data, results and trained models
are not published. Rebuilding them needs an ORFS checkout, Docker and many hours,
and the saved raw-input model has no training record to rebuild it from.

## Words used here

| Word | Meaning |
|---|---|
| HotSpot | An external heat simulator. It makes the thermal labels. |
| PDNSim | OpenROAD's power-grid analysis (`analyze_power_grid`). |
| Power estimate | Cell area weighted by cell type, scaled to a fixed 10 W/mm^2. It is not a power analysis. HotSpot gets this same map. (The weighting was missing on seven designs until 2026-12-03; fixed, data and results rerun.) |
| Blur | A Gaussian smoothing of an input map. It needs no training. |
| U-Net, FNO | Two kinds of neural network. |
| Error | Mean squared error against the simulator's map. Lower is better. |
| Rescaled | Each predicted map is stretched to 0..1 before scoring. |
| Family test | All versions of one circuit are removed from training, then scored. |

## Status

| Tools | Status | Main entry points |
|---|---|---|
| EM ranking and reports | Working on nangate45 and sky130hd. Relative ranking only. | `src/reliability/` |
| sky130hd current-limit comparison | Working, but the answer depends on stated conditions. | `src/reliability/em_ranking.py` |
| Thermal train, predict, report (default raw inputs) | Runs. The saved model is worse than a plain blur of the power estimate on all 30 designs (rescaled). | `src/training/train_thermal.py`, `src/inference/` |
| Thermal power-estimate input (`--inputs power`) | Experimental. Failed the test for becoming the default. | same, plus `src/data_collection/extract_power_estimate.py` |
| FNO (`--arch fno`) | Experimental. The decision was to stay on U-Net. | `src/models/fno.py` |
| IR-drop train, predict, report | Experimental. Not shown to beat simple baselines. | `src/training/train_irdrop.py`, `src/inference/*irdrop*.py` |
| EM fix advice (`em_advise.py`) | Working on sky130hd. Advice only; no recommendation has been tried except the one trial below. | `src/reliability/em_advise.py` |
| EM fix-trial judge (`em_fix_judge.py`) | Working. One trial judged (aes, wider top straps): rejected. | `src/reliability/em_fix_judge.py` |
| Demo page and PDF | Working from stored results. | `src/research.py`, `src/report_pdf.py` |
| Placement feedback loop | Failed its test (the gate). The loop was not built. Kept as a record. | `archive/loop/` |
| Congestion models | Not examined in recent work. Only the model and dataset classes that the tests cover are kept. | `src/models/gnn.py`, `src/training/dataset.py` |
| Experiment scripts | Research harnesses for the findings below. | `src/training/*_eval.py`, `arch_sweep.py`, `diagnose_thermal.py` |

Left behind when this repository was made, because they were broken or untested:
the congestion pipeline (`run_pipeline.sh`, `pipeline/`, which called scripts that
no longer exist), `inference/evaluate.py` (imports modules that do not exist),
and the congestion training and prediction scripts (`train_unet.py`,
`train_gnn.py`, `graph_dataset.py`, `predict.py`).

## Results

Evidence strength:

- **Reviewed**: an independent reviewer checked or recomputed it. Fixes made
  after a review were often checked only by the author.
- **Author only**: tests and the author. No independent review.
- **Single run**: one training run or one layout per setting.

Entry names below are headings in DESIGN_RUNS.md, shortened.

### Thermal

Targets are scaled 0..1 per design. "Score" says how error was measured:
**unscaled** is MSE on the output as produced, **rescaled** stretches each
prediction to 0..1 first, and **x1000** is rescaled MSE times 1000. Medians.

| Question | Answer | Score | Evidence | Entry |
|---|---|---|---|---|
| Does FNO beat the U-Net? | At first yes, with raw inputs. Under equal rescaling the error lead is not shown. | unscaled, then rescaled | Reviewed | 2026-10-01 (later); 2026-11-03 Symmetric result |
| Does normalising inputs matter? | Yes for the U-Net (0.0422 to 0.0146 with added blur channels). FNO's lead goes away. | unscaled | Reviewed | 2026-11-04 Input-normalisation result |
| Should production switch to FNO? | No. One gate failed narrowly. | unscaled | Reviewed | 2026-10-02 (latest) FNO readiness |
| Do the networks beat simple methods without the power map? | No. On unnormalised inputs both were worse than a per-design-normalised linear model (0.0127, before the weighting fix, not rerun). With normalised inputs they were not shown to differ, and the linear model still had the lowest median. | rescaled | Reviewed | 2026-11-03 Symmetric result; 2026-11-04 |
| Was the first blur baseline fair? | No, it was mis-scaled. Claims built on it are withdrawn. | unscaled | Reviewed | 2026-11-02 (later) diagnostics |
| Does the power estimate help? | Yes, for all four setups tested. | unscaled | Reviewed | 2026-11-30 result and review |
| Then do networks beat a blur of it? | Not shown overall. Exploratory split: blur better on 14 full-grid designs, networks better on 16 coarse-grid ones. | rescaled | Reviewed; split is post hoc | 2026-11-30 (review) |
| Where does the gain come from? | Mostly from the map, which is HotSpot's own input (about 20 to about 2 on 5 designs, before the weighting fix). | x1000 | Reviewer's own control runs, not rerun | 2026-11-30 (integration review) |
| Is the power-map model better in a single before-and-after run? | **Cannot be said.** Its score depends on which epoch is kept, chosen on 4 designs: 1.8 before the weighting fix, 4.9 after (blur 4.6), and 1.85 for the same run's last epoch. Do not quote any of these. | x1000 | Reviewed | 2026-12-03 cell-weighting rerun |
| Should the power U-Net be the default? | **No.** Family test: network 4.2, blur 2.7, linear 2.7 (3.9 before the weighting fix; same decision). | x1000 | Reviewed 2026-12-03 | 2026-12-03 cell-weighting rerun |

The blur is suggested as the quick HotSpot estimate. No blur predictor was added
to the production scripts. The choice between the blur and the linear model was
not tested. In the earlier power-map experiment, a network had about half the
blur's error on the 16 coarse-grid designs. In the family test the two were about
level there (7.7 and 6.7 after the weighting fix).

### IR-drop and placement loop

| Question | Answer | Evidence | Entry |
|---|---|---|---|
| Does another architecture beat the U-Net on IR-drop? | Not shown. | Reviewed (per commit d48984659; not recorded in the log) | 2026-10-01 (irdrop later) |
| Do the models beat a simple blur? | **No model clearly does.** The earlier large error win came from a mis-scaled blur. Calibrated, the U-Net wins 17 of 30 (p=0.64), and blur matches or beats the models on rank order. | Reviewer's own recomputation | 2026-11-02 (later) |
| Do they beat a constant? | Not shown. | Reviewed | 2026-11-03 Symmetric; 2026-11-04 |
| Does input normalisation help IR-drop? | No demonstrated effect. | Reviewed | 2026-11-04 |
| Can the thermal model steer placement density? | **FAIL** on all three criteria. On aes and ibex even HotSpot did not respond in a steady order. A blur of cell density ranked variants better than the model. | Pre-set rules; tooling reviewed; single seed, 4 designs | 2026-09-26 Stage B gate |

### Electromigration

| Question | Answer | Evidence | Entry |
|---|---|---|---|
| Can wires and vias be ranked? | Yes, as a relative ranking by J. Via currents match real vias. | Reviewed twice | 2026-12-01 result |
| Are cell-pin links covered? | No. The largest omitted link carried 111% (gcd) and 99.9% (ibex) of the busiest ranked metal1 wire piece's current (as-designed VDD only). | Reviewer's one-off | 2026-12-01 result |
| Does input activity change the order? | Little on gcd and ibex (order agreement at least 0.94). | Reviewed | 2026-12-02 ground network, activity, swerv |
| Does the supply layout change it? | **A lot** on ibex and swerv (table below). | Reviewed | 2026-12-02 supply-layout sensitivity |
| Do via currents balance, with direction? | Yes on all 14 nangate45 runs (0.99995 to 1.00007). It reuses PDNSim's circuit, so it is not independent of PDNSim. Its 5% per-via limit was chosen after seeing the data. | Reviewed | 2026-12-02 signed conservation check |
| What does bump spacing do? (first scan) | **Could not be measured.** PDNSim kept different numbers of bumps in different places. | Reviewed | 2026-12-02 bump-pitch scan |
| Same, every bump site kept | swerv: worst drop rose and top-10 retention fell at wider spacing. ibex: no such pattern. These are observations on 8 runs, not an effect of spacing. | Reviewed; one layout per spacing | 2026-12-02 every site kept |

How many of the 10 worst units (wires / vias) stay in the top 10 under another
supply:

| Design | Pin removed | Points near quarter centres |
|---|---|---|
| gcd | not possible (no pin) | 9 / 10 (the four points collapse to two; gcd's grid offers only 12 supply points) |
| ibex | 4 / 1 | 7 / 2 |
| swerv | 1 / 0 | 0 / 0 |

"Pin removed" is an extreme case: a single bump in one corner on ibex, three
bumps on swerv. Do not read it as typical. Vias tie in stacks of three, which
exaggerates "kept in top 10": under the quarter points on ibex, 6 of the 10 worst
vias moved only to ranks 11-20.

### sky130hd current limits

Entry: "2026-12-02 (result) — sky130hd current-limit comparison". Evidence:
reviewed (usage figures and matching); the 105 C and per-array rows were added
after review and checked only by tests and the author. VDD, as designed, default
activity, `DCCURRENTDENSITY AVERAGE` limits at 90 C, via limits read per cut.

| | gcd | ibex | aes | riscv32i | jpeg |
|---|---|---|---|---|---|
| Largest usage (a met4-met5 via) | 59.4% | 5.1% | 74.9% | 6.6% | 48.7% |
| Units at 50% or more | 3 | 0 | 95 | 0 | 0 |
| Balance check A2 | pass | not computed | not computed | not computed | not computed |
| ESTIMATE at 105 C: combinations of 6 with something over | 5 | 0 | 6 | 0 | 3 |
| Vias over, if the limit were per via array | 1 | 0 | 311 | 0 | 21 |

**Under these conditions nothing is over. That does not survive changing them.**

- The 105 C row scales the limit with Black's equation, the usual EM lifetime
  formula. It is not in the technology file. The 6 combinations are 3 activation
  energies times 2 current exponents. Power comes from a 25 C library.
- At 125 C every design has at least one combination with something over. Values
  above 1000% there are long extrapolations.
- "Per cut" is read from the file's comment. It was not confirmed elsewhere.
- met5 is not compared: every met5 node is a supply point. So met4-met5 via
  currents reflect only the load below each via.
- On gcd, aes, riscv32i and jpeg the worst via was matched by a fallback rule (row
  end offset from the via). The review verified the rule against the netlist.
- li1 has no limit. Some other layers had nothing to compare; reports list them.
- The limit parser cannot read the gf180 or ihp-sg13g2 technology files.
- via3 and via4 resistances look low and are unverified.

## Reproducibility

In git: code, tests, docs/DESIGN_RUNS.md and this file.

Only on the author's machine (ignored by `.gitignore`):

| Item | What it is | To regenerate (not run) |
|---|---|---|
| `$ORFS_FLOW_DIR/results/` | Routed designs | Run ORFS `make` for each design. The thermal set has 30 designs on 6 platforms. |
| `workspace/data/*.npz` | Features, thermal and IR-drop labels, power estimates | The two batch extractors, then `--backfill`. Regenerating the 90 files took about 4.5 hours of running time (mostly HotSpot). Routing the 18 designs added on 2026-09-16 took about 3.2 hours. |
| `workspace/checkpoints/` | Trained models | `train_thermal.py`. A reviewer found the seeded power model reproduces exactly. The saved raw model has no training record. |
| `workspace/experiments/` | Result JSON, HTML reports, EM folders | Rerun each experiment's stages; EM as above. |

The routing log notes that the built-in copy of the flow in the
`openroad/orfs:latest` image can be older than the checkout (see "2026-09-16 (later) — 30-design real routed dataset").

Some report text is **fixed in the code** and goes stale if a design is
re-routed. Examples: the 111% and 99.9% pin-link figures, the reviewer's
0.1% / 1.8% solve comparison, the via-resistance rerun figures (59.4% to 56.9%,
74.9% to 67.5%), the antenna-diode explanation, and the overview's "single bump"
and "three bumps" wording.

## Limits: what not to claim

**Thermal**
- Nothing about real chip heating or temperatures in degrees. Labels are HotSpot
  fed a weighted-area map at a fixed power density.
- Do not say: "the U-Net ties blur", "FNO beats blur", or "FNO beats the U-Net"
  without its conditions.
- Do not use the 5-design result as proof for unfamiliar circuits.
- 30 designs from 9 circuit families. They are not independent.
- Cell-type weighting was missing on 7 of them until 2026-12-03 (3 ihp-sg13g2
  designs badly, 4 ibex builds by one cell). Older numbers in the log use the old data.

**IR-drop**
- Do not say the models beat blur decisively. That claim was withdrawn.
- "Not shown to differ" does not mean "equal". The test has little power.
- Maps are relative within a design.

**Electromigration**
- No lifetimes in years, no signoff. Do not compare lifetimes across designs, or
  wires with vias.
- Supply is PDNSim's model, not a real pad or bump layout.
- Loads are default switching activity, not simulated activity.
- Cell-pin links, cell metal, signal and clock nets are not checked.
- DC average only: no AC/RMS limits, no Blech (short-length) effect, no uneven
  current within a via array.
- "Nothing over the limit" does not mean safe.

## Open items and next steps

Planned, **not done**:

1. A review of the whole repository.

Other ideas from the log, none started:

- EM: include the grid-to-cell-pin links; model the Blech effect.
- IR-drop: the log says the limit is likely the labels or inputs (power and
  power-grid information), not input scaling. The label files already hold an
  area-based `current_density_proxy` that the models do not take as input.
- Thermal: check that OpenROAD can give per-cell power for better labels, then
  retest whether a network is needed at all.
- The XGBoost comparison never ran.
