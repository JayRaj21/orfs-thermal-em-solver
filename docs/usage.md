# Usage

How to run each tool in
[orfs-thermal-em-solver](../README.md). Results and caveats are in
[findings.md](findings.md); the dated record is [DESIGN_RUNS.md](DESIGN_RUNS.md).

Contents: setup, environment variables, workspace layout, Docker image, demo,
fix advice, fix-trial judge, PDF, demo path, and per-track commands
(electromigration, thermal, IR drop, placement loop).

## Setup

You need:

1. An ORFS checkout with routed designs, for example
   `flow/results/nangate45/gcd/base/`. Set `ORFS_FLOW_DIR` to its `flow/` folder.
2. A workspace folder that holds `data/`, `checkpoints/` and `experiments/`. Set
   `ORFS_ML_WORKSPACE` to it, or leave it unset to use `workspace/` in this repository
   (ignored by git). It starts empty; see [Reproducibility](findings.md#reproducibility) for what fills it.
3. The local Docker image `openroad/orfs-ml:latest` (OpenROAD, HotSpot, ML packages) for
   the extraction steps (see "Docker image" below). Set `OR_IMAGE` to use another tag.
   The tools never pull or build an image.
4. Host Python packages: `pip install -r requirements-host.txt` (versions as installed
   where the results were made). `requirements-image.txt` lists the versions found in
   the image.

```bash
export ORFS_FLOW_DIR=/path/to/OpenROAD-flow-scripts/flow
export ORFS_ML_WORKSPACE=/path/to/workspace      # optional
python3 -m unittest discover -s tests            # the tests that need no checkout or workspace
python3 src/research.py list                     # what exists for which design
```

All commands run from the repository root. `src/paths.py` is the one place that
resolves both folders; most tools also take `--flow-dir` or `--workspace`-style options.


## Environment variables

| Variable | Meaning |
|---|---|
| `ORFS_FLOW_DIR` | The `flow/` folder of an ORFS checkout with routed designs. |
| `ORFS_ML_WORKSPACE` | Workspace folder. Default: `workspace/` in this repository (ignored by git). |
| `OR_IMAGE` | Docker image tag. Default: `openroad/orfs-ml:latest`. |

## Workspace layout

The workspace holds `data/` (features and labels, `.npz`), `checkpoints/` (trained
models) and `experiments/` (result JSON, HTML reports, EM folders, the demo page).
It starts empty. See [Reproducibility](findings.md#reproducibility) for what fills it.

## Docker image

Every tool that needs OpenROAD or HotSpot runs `docker run` on the local image
(`src/container.py` for Python, `src/data_collection/docker_lib.sh` for the shell
scripts): as the calling user, without network (`--network none`), with `--pull never`
and `--init`, the inputs mounted read-only and one output folder writable. The Python
callers that can time out (`extract_em_segments.py`, `extract_power_estimate.py`,
`power_input_eval.py`, `em_fix_judge.py`) also name the container and kill it when the
timeout fires. None of these tools needs a network. They no longer go through the ORFS
`util/docker_shell`, and nothing is written into the ORFS checkout. Converted:
`extract_em_segments.py`, `extract_power_estimate.py`, `power_input_eval.py`, `em_fix_judge.py`,
`predict_thermal.py --odb`, `predict_irdrop.py --odb`, and `extract_thermal_batch.sh`,
`extract_irdrop_batch.sh`, `extract_existing.sh` and the extraction steps of
`batch_run.sh`. `--odb`, `--spef` and `--liberty` of the two predictors are now host
paths (an old `/work/...` path is read as `$ORFS_FLOW_DIR/...`); the batch scripts
write to the workspace `data/` folder (`ORFS_ML_WORKSPACE`).

Still on the ORFS `util/docker_shell`, because they run the ORFS flow and so must write
into the checkout's `results/`: the `make` step of `batch_run.sh`,
`generate_variants.sh`, and the scripts in `archive/loop/` (not converted, not run).

The image used for the stored results (read from the local image, not rebuilt):
id `sha256:00d230bf...3c321c9f` (created 2026-08-10), on `openroad/orfs:latest`
(`sha256:6431578e...e12e85b`, created 2026-05-29); Python 3.10; numpy 2.2.6, scipy 1.15.3,
scikit-learn 1.7.2, xgboost 3.2.0, torch 2.13.0, torch-geometric 2.8.0.post1 (no
matplotlib). HotSpot is `/usr/local/bin/hotspot` (sha256 `5ed0bb52...b4375`); its source
tree was deleted in the build, so its git commit is unknown and the Dockerfile cannot
pin it. `requirements-image.txt` holds these versions.

`docker/Dockerfile` now pins the base image by digest and installs
`requirements-image.txt`. **That change is untested: the image was never rebuilt here.**
To build it (do not expect the same HotSpot), from the repository root:

```bash
docker build -f docker/Dockerfile -t openroad/orfs-ml:latest .
```

Checked with the real image (scratch output only): see the 2026-12-14 entry
"Docker calls converted, image facts recorded" in `docs/DESIGN_RUNS.md`.

## One-command demo

`research.py` calls the existing tools; it does not replace them:

```bash
python3 src/research.py list                            # what exists for which design
python3 src/research.py demo --design nangate45/gcd     # one page: thermal, IR drop, EM
python3 src/research.py em --design sky130hd/gcd        # one section, printed (also thermal, irdrop)
python3 src/research.py serve --design nangate45/gcd    # if the page's links do not open
```

Each section of the page gives one headline, its pictures and tables, and at
most four points to read with it; the rest is folded under "More detail".

Some browsers cannot read files from hidden folders or from outside the user's
own folders (for example a snap-packaged Firefox): the page then opens from a
copy and its links lead nowhere.
`serve` prints an address that works. It serves the experiments folder to this
machine only (127.0.0.1, port 8765 or a free one) until Ctrl+C. It builds
nothing, so run `demo` first.

The page is written to `workspace/experiments/demo/<platform>_<design>/index.html`, in a
few seconds, from stored results. It writes nowhere else and refuses a folder it
did not make. EM needs an existing ranking, or `--run-docker` to make one under
the demo folder. IR drop shows no model prediction, because no IR-drop model file
exists here: it shows PDNSim's map, a blur of where the cells are, and stored
scores. Say with it: on `nangate45/gcd` and `sky130hd/gcd` a constant guess
scores closer than either IR-drop network.

## Fix advice (sky130hd only, advice only)

```bash
python3 src/reliability/em_advise.py --dir workspace/experiments/em/sky130hd_aes_base \
    --flow-dir <flow folder of the checkout that built the design>
```

Writes `advice.html` beside the run: the most stressed wires and vias grouped by
cause, fixes and fallbacks, what must not get worse, and what cannot be judged.
It changes no design. The files it writes name the flow folder only by its last
path component.

## Fix-trial judge (sky130hd aes)

```bash
python3 src/reliability/em_fix_judge.py check-grid --tag em_ref        # needs Docker
python3 src/reliability/em_fix_judge.py judge --ref em_ref --cand em_wide302 \
    --base-flow-dir <flow folder of the checkout that built the existing design>
```

Judges one power-grid change against an unchanged reference run by rules written before
either was run: nothing may be worse at the stored precision, and a check without a value
is unverified, never passed. Its verdict is `candidate`, `rejected: ...` or
`unverified: ...`, never "safe". The one trial so far (widening both top straps to
3.02 um) was rejected: setup timing and slew got worse (DESIGN_RUNS.md, entry
"2026-12-14 (result) — EM fix trial on sky130hd aes").

## One standalone PDF

```bash
python3 src/report_pdf.py                      # workspace/experiments/report/research_summary.pdf
python3 src/report_pdf.py --author "Name"      # no name is printed unless given
```

Tables and pictures come from the stored results; the study-level findings are
typed in the script from the dev log. IR drop: compare like with like. Scored as
produced, each network is closer than a constant guess on 14 of 30 designs; the
"5 and 6 of 30" figure sets stretched network maps against an unstretched
constant.

## Demo path

The longer path, report by report. All commands are run from the repository root. They read stored results and write only report
pages. They need the `data/`, `experiments/` and `checkpoints/` folders of the workspace.

```bash
C=src
W=${ORFS_ML_WORKSPACE:-workspace}
```

**1. EM overview (nangate45: gcd, ibex, swerv).**

```bash
python3 $C/reliability/em_overview.py --out $W/experiments/em/overview.html
```

Shows limits first, then checks, current density, worst wires and vias,
temperature scenarios and supply what-ifs.
Say: "This ranks wires within one design. It gives no lifetimes and is not
signoff. Where power enters is an assumption, and it changes the list."

**2. sky130hd current limits.** Open
`$W/experiments/em/sky130hd_gcd_base/report.html`, then
`sky130hd_aes_base/report.html` next to it.

Shows each wire and via against the technology file's DC limits, with the
conditions beside the headline.
Say: "With PDNSim's supply, default activity, limits at 90 C and via limits read
per cut, nothing is over. At an estimated 105 C (in some or all of the assumed
constants), or with via limits per array, gcd, aes and jpeg have units over.
The current-balance check could only be computed for gcd (it passed); for the
other four the circuit solve was refused."

**3. Thermal comparison.**

```bash
python3 $C/inference/compare_thermal_report.py \
    --out $W/experiments/thermal_compare_report.html
```

This one is not just a page of stored results: it loads both checkpoints, runs
them, and needs `torch`. It shows HotSpot beside the saved raw-input model, a power-input model and a plain
blur.
Say: "Do not read the power-input model's numbers on this page as evidence: they
depend heavily on which epoch was kept, chosen on four designs. What holds is
that the blur beats the saved model on all 30 designs. HotSpot was given the same
map that the power-input model and the blur use."

**4. The follow-up that reverses the hope.** Open
`$W/experiments/family_holdout_report.html`.

Say: "On circuits with no relative in training, the network did not beat the
blur or a linear model. It is not the default. Its numbers were reproduced by an
independent reviewer on 2026-12-03."

**5. IR-drop.** Open `$W/experiments/input_norm_eval_report.html` (IR-drop
section). The blur comparison is not on this page; it is in the DESIGN_RUNS.md
entry "2026-11-02 (later)".

Say: "No model clearly beats a simple blur, and none is shown to beat a constant
guess. That is a finding, not a missing step."

Do not run `run_thermal_demo.sh` during a demo. It trains a model and
**overwrites** `checkpoints/thermal_best.pt`, the "saved model" in step 3.
`experiments/bakeoff_report.html` is outdated (its blur comparisons are wrong).


## How to run each tool

### What was checked for this file

| Mark | Meaning |
|---|---|
| ran | Run for this README, with output sent to a scratch folder. |
| help | Only `--help` (or `bash -n`) was run. |
| not run | Not run for this README. |

There are 18 test files. With `ORFS_FLOW_DIR` set and the workspace in place,
`python3 -m unittest discover -s tests` runs 629 tests: 627 pass and 2 skip (they need
`xgboost`). Without `ORFS_FLOW_DIR` and the workspace it runs the same 629 and 48 skip,
with no failures.
GitHub Actions runs the second form (`.github/workflows/tests.yml`). The shell scripts (`src/*.sh`,
`src/data_collection/`, `archive/loop/`) pass `bash -n`.

```bash
python3 -m unittest discover -s tests               # ran
python3 archive/loop/test_gate.py                    # not run (written for the old layout)
```

### Prerequisites

- Routed designs under `$ORFS_FLOW_DIR/results/<platform>/<design>/base/`.
- Docker image `openroad/orfs-ml:latest` (OpenROAD, HotSpot, ML packages), for
  extraction. HotSpot's version is not pinned in the Dockerfile. Build (not run), from the repository root:
  `docker build -f docker/Dockerfile -t openroad/orfs-ml:latest .`
- Host Python packages from `requirements-host.txt`.
- Trained models under `checkpoints/`. They are not in git.

### Electromigration

Order: extract, rank, compare, overview. Example for one nangate45 design:

```bash
R=$C/reliability; E=$W/experiments/em
python3 $R/extract_em_segments.py --design nangate45/ibex                   # help; needs Docker
python3 $R/extract_em_segments.py --design nangate45/ibex --supply nopin    # help
python3 $R/extract_em_segments.py --design nangate45/ibex --supply quad     # help
for s in "" _nopin _quad; do
  python3 $R/em_ranking.py --dir $E/nangate45_ibex_base$s                   # ran on other folders
done
python3 $R/em_compare.py --dirs $E/nangate45_ibex_base \
    $E/nangate45_ibex_base_nopin $E/nangate45_ibex_base_quad \
    --out $E/compare_ibex_supply                                            # ran on gcd activity folders
python3 $R/em_overview.py --out $E/overview.html                            # ran
```

| Step | Output |
|---|---|
| Extract | A folder `experiments/em/<platform>_<design>_<tag>...` with PDNSim currents, grid geometry and the circuit solve |
| Rank | `report.html` and `ranking.json` in that folder |
| Compare | `compare.html` and `compare.json`; the first `--dirs` folder is the reference |
| Overview | One HTML page. By default it needs gcd, ibex and swerv base rankings and `compare_<design>_supply` folders. |

Ranking also needs the design's thermal label,
`data/<platform>_<design>_<tag>_thermal_labels.npz` (for the temperature
pattern). gcd has no power pin, so `--supply nopin` is refused for it.

Main options:

| Option | Meaning |
|---|---|
| `--net VSS` | Analyse the ground grid. Default is VDD. |
| `--activity-scale S` | Multiply input-port switching activity. Not a real workload. |
| `--supply design\|nopin\|quad\|bumps` | Where power enters. All but `design` are what-ifs. |
| `--bump-pitch P --bump-size S` | Whole micrometres, with `--supply bumps`. |
| `--bump-interval N` | Passed to PDNSim. `1` keeps every bump site on the die. |
| `--tag`, `--out-dir` | Result variant (default `base`) and output folder. |
| `em_ranking.py --t-base`, `--labels` | Base temperature (default 105 C), label file. |

Platforms are **nangate45** and **sky130hd** only. sky130hd differs:

- A generated "stub" library gives zero power to cells with no power data (tap,
  filler). Without it the circuit export fails.
- The circuit solve can be refused (a few negative loads). The balance check A2
  then reads "not computed". It is never counted as a pass.
- PDNSim's report lists no cell-pin rows, so the pin-link check A1b is not
  computed.
- The report adds a comparison with the technology file's current limits.
- No `setRC` file is used.
- Only as-designed VDD runs are recorded in the log for sky130hd. The overview
  page does not include it.

### Thermal

```bash
# extraction (help only; needs Docker; writes into data/)
OR_IMAGE=openroad/orfs-ml:latest bash $C/data_collection/extract_thermal_batch.sh
python3 $C/data_collection/extract_power_estimate.py --backfill          # help

# training (help only)
python3 $C/training/train_thermal.py --epochs 200                        # raw inputs
python3 $C/training/train_thermal.py --inputs power --seed 0 --epochs 200

# inference and reports
python3 $C/inference/predict_thermal.py \
    --features $W/data/nangate45_gcd_base_features.npz \
    --checkpoint $W/checkpoints/power/thermal_best.pt --out predicted.npz   # ran
python3 $C/inference/visualize_thermal.py \
    --checkpoint $W/checkpoints/thermal_best.pt --out thermal_report.html   # ran
python3 $C/inference/compare_thermal_report.py                              # ran
bash $C/run_thermal_demo.sh --help                                          # help
bash $C/run_visualize.sh                                                    # not run (visualize_thermal.py over workspace/data, log to workspace/experiments)
```

- Training writes to `checkpoints/`, or `checkpoints/power/` with
  `--inputs power`. It overwrites a model of the same kind.
- Prediction writes a relative map in 0..1. It is not in degrees.
- A power model needs `<name>_power_estimate.npz`. `run_thermal_demo.sh` and the
  batch extractor do not make it; use `extract_power_estimate.py`.
- `predict_thermal.py --odb <3_place.odb>` takes a host path (an old `/work/...` path is
  translated to `$ORFS_FLOW_DIR/...`). Run against the real image for nangate45/gcd; see the
  2026-12-14 log entry.
- `visualize_thermal.py` labels gf180, ihp-sg13g2 and sky130hs designs as
  sky130hd in its filter. It shows relative maps only (each stretched to its own
  range); its scores include designs used for training. The temperatures printed
  for the reference are HotSpot label values, which are not realistic.
- Family test: `training/family_holdout_eval.py --stage gate|train|analyze`
  (help). Power-map experiment: `training/power_input_eval.py` (help).

### IR-drop

```bash
bash $C/data_collection/extract_irdrop_batch.sh                  # not run (bash -n); Docker
python3 $C/training/train_irdrop.py                              # help
python3 $C/inference/predict_irdrop.py --help                    # help
python3 $C/inference/visualize_irdrop.py --help                  # help
```

Extraction uses PDNSim and needs `6_final.odb` and `6_final.spef`. No IR-drop
checkpoint is stored in this repository, so train before predicting.

### Placement loop and congestion

`archive/loop/run_gate.sh` (`--dry-run` available; `bash -n` only) repeats the failed
gate; it was written for the old layout and is not expected to run as is. It takes hours. The congestion scripts (`extract_existing.sh`,
`batch_run.sh`) were not run. The congestion label files they need are not in
the workspace `data/` that was used for this README.

