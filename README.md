# orfs-thermal-em-solver

Thermal and IR-drop prediction and electromigration screening for OpenROAD-flow-scripts designs.

This is a research project with a demo. It works on designs routed with
[OpenROAD-flow-scripts](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts) (ORFS).
It screens and compares. It is not signoff, and it gives no lifetimes.

## What's inside

| Component | What it does | Status |
|---|---|---|
| Thermal prediction | Small neural networks predict the heat map that the HotSpot simulator gives for a placed design. | Runs. The saved model is worse than a plain blur on all 30 designs. |
| IR-drop prediction | Predicts where IR drop (voltage lost in the power grid) is worst. | Experimental. No model is shown to beat a blur or a constant. |
| Electromigration ranking | Ranks power-grid wires and vias by current density. Includes what-if studies of where power enters and of input activity. | Working on nangate45 and sky130hd. Relative ranking only. |
| Current-limit comparison (SkyWater) | Compares current density with the sky130hd technology file's limits. | Working. The answer depends on stated conditions. |
| Fix advice and trial judge | Advises on power-grid fixes (sky130hd). Judges whether a tried fix is better. | Working. One trial judged: rejected. |
| Demo page and PDF report | One page per design, and one standalone PDF summary, built from stored results. | Working from stored results. |
| Archive (placement loop) | A feedback loop that would steer placement from the thermal model. | Failed its gate. Not built. Kept as a record. |

Electromigration (EM) is the slow wear of metal that carries high current density.
PDNSim is OpenROAD's power-grid analysis. A PDK is a process design kit, the
foundry's technology files.

## Quick start

You need:

- An ORFS checkout with routed designs, for example `flow/results/nangate45/gcd/base/`.
- Docker with the local image `openroad/orfs-ml:latest`. The tools never pull or build an image.
- Python 3 and the packages in `requirements-host.txt`.
- `ORFS_FLOW_DIR`: the `flow/` folder of the checkout.
- `ORFS_ML_WORKSPACE`: a folder for data, models and results. Optional; the default is `workspace/`.

Run all commands from the repository root:

```bash
pip install -r requirements-host.txt
export ORFS_FLOW_DIR=/path/to/OpenROAD-flow-scripts/flow
python3 src/research.py list                            # what exists for which design
python3 src/research.py demo --design nangate45/gcd     # build one page: thermal, IR drop, EM
python3 src/research.py serve --design nangate45/gcd    # open it in a browser
python3 -m unittest discover -s tests                   # tests that need no checkout or workspace
```

The data, results and trained models are not in git, so `list` and `demo` need a
populated workspace. See [docs/usage.md](docs/usage.md) for every tool and option.

## Results at a glance

Details, evidence strength and conditions are in [docs/findings.md](docs/findings.md).

- **Thermal.** The saved thermal model is worse than a plain blur of the power
  estimate on all 30 designs (rescaled scores). On circuits with no relative in
  training, the power-input network did not beat the blur or a linear model.
- **IR drop.** No model clearly beats a simple blur, and none is shown to beat a
  constant guess. An earlier large win came from a mis-scaled blur and is withdrawn.
- **EM ranking.** Wires and vias can be ranked by current density, as a relative
  ranking. The supply layout (where power enters) changes the ranking a lot on
  ibex and swerv. Input activity changes it little on gcd and ibex.
- **SkyWater limits.** With PDNSim's supply, default activity, limits at 90 C and via
  limits read per cut, nothing is over. At an estimated 105 C, or with via limits
  per array, gcd, aes and jpeg have units over. The answer depends on these conditions.
- **Fix trial.** Widening both top straps of sky130hd aes to 3.02 um was rejected:
  setup timing and slew got worse.
- **Placement loop.** The thermal model could not steer placement density. The gate
  failed on all three criteria, so the loop was not built.

## Limits

- The references are simulators (HotSpot and PDNSim), not measurements on silicon.
  Nothing was compared with a measured chip.
- This is not signoff. It gives no lifetimes. "Nothing over the limit" does not mean safe.
- The supply is PDNSim's model, not a real pad or bump layout. Loads use default
  switching activity, not simulated activity. The power estimate is cell area
  weighted by cell type, not a power analysis.
- Thermal and IR-drop maps are relative within a design, not temperatures in degrees.
- The data, results and trained models are not in git. Rebuilding them needs an ORFS
  checkout, Docker and many hours. See
  [Reproducibility](docs/findings.md#reproducibility).

## Repository layout

```
src/            Tools: research.py (demo), report_pdf.py, container.py, paths.py
  reliability/    EM extract, rank, compare, overview, advise, judge
  training/       Thermal and IR-drop training and experiment scripts
  inference/      Prediction and report pages
  data_collection/ Batch extraction (Docker)
  models/         U-Net, FNO and other network code
tests/          Unit tests (run with python3 -m unittest discover -s tests)
docs/           usage.md, findings.md, DESIGN_RUNS.md (dev log)
docker/         Dockerfile for the local image
archive/        Placement loop (failed its gate), kept as a record
workspace/      Data, checkpoints and experiments; ignored by git
```

## Documentation

- [docs/usage.md](docs/usage.md): setup and commands for each tool.
- [docs/findings.md](docs/findings.md): results, evidence strength, limits and open items.
- [docs/DESIGN_RUNS.md](docs/DESIGN_RUNS.md): the dated development log, newest first.
  Later entries correct earlier ones. Start with "2026-11-30 — Current state".

## Status and provenance

This repository was extracted from a fork of OpenROAD-flow-scripts at commit
197727eb0. The Dockerfile pins its base image by digest. That change is untested: the image
was never rebuilt.

## License

BSD-3-Clause. See [LICENSE](LICENSE). Third-party material is in [NOTICE](NOTICE).
