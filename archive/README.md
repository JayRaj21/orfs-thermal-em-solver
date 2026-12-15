# Archive

`loop/` holds the placement-density loop: the attempt to steer placement with the
thermal surrogate. It stopped at its pre-set gate, because the surrogate did not rank
placement-density variants of one design in the same order as HotSpot. The code is kept
as the record of that negative result. It is not run in CI and the tests in the main
suite do not cover it. See `loop/README.md` for how its scripts relate to the current
layout.
