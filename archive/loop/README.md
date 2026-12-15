# Placement-density loop (archived)

This is the attempt to steer placement with the thermal surrogate. It was stopped
because it failed its pre-set gate: the surrogate did not rank placement-density
variants of one design in the same order as HotSpot well enough. The pre-registered
criteria and the outcome are in `docs/DESIGN_RUNS.md` (search for "Stage B" and the
2026-09-25 entry).

The code is kept as a record of the negative result. It is not part of the test
suite and is not run in CI.

- The scripts here were written for the old layout, where they ran inside an ORFS
  checkout. They have only had their imports pointed at `src/`; `test_gate.py` still
  builds throwaway copies of the old tree and has not been ported.
- `src/loop/` holds the two modules from the loop that live code still imports:
  `train_lodo.py` (leave-one-design-out training, `family_of`) and `thermal_metrics.py`.
