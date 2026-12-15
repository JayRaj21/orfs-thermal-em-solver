#!/usr/bin/env bash
# Collect congestion training data for a set of designs. Not examined in recent work and not run since the extraction.
# Runs each design through placement + GRT, then extracts features and labels.
#
# Usage: bash batch_run.sh [--grid N] [--out-dir DIR]
#
# Run from the repository root, with ORFS_FLOW_DIR set to the ORFS flow/ folder.
# The placement and routing step (`make grt`) still runs through the ORFS util/docker_shell,
# because it writes into the checkout's results/. The two extractions run through
# `docker run` (results/ read-only, the output folder the only writable mount).
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/docker_lib.sh"
or_help "$@"
or_locate
GRID=64
OUT_DIR="$DATA_DIR"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --grid)    GRID="$2";    shift 2 ;;
        --out-dir) OUT_DIR="$(realpath -m "$2")"; shift 2 ;;
        *) echo "Unknown arg: $1" >&2; exit 1 ;;
    esac
done

mkdir -p "$OUT_DIR"

# Designs to collect data from — mix of sizes and complexities
DESIGNS=(
    "nangate45/aes"
    "nangate45/gcd"
    "nangate45/jpeg"
    "nangate45/swerv"
    "nangate45/swerv_wrapper"
    "nangate45/ibex"
    "nangate45/coyote_tc"
    "nangate45/tinyRocket"
    "sky130hd/gcd"
    "sky130hd/ibex"
    "sky130hd/jpeg"
    "sky130hd/aes"
)

ok=0
fail=0

for entry in "${DESIGNS[@]}"; do
    platform="${entry%/*}"
    design="${entry#*/}"
    tag="${platform}_${design}"
    features_out="/out/${tag}_features.npz"
    labels_out="/out/${tag}_labels.npz"
    config="/work/designs/${platform}/${design}/config.mk"

    echo "=== $tag ==="

    # Check config exists
    if [[ ! -f "${FLOW_DIR}/designs/${platform}/${design}/config.mk" ]]; then
        echo "  SKIP — no config.mk"
        continue
    fi

    # Run through GRT (make's dependency chain handles place+cts+grt)
    echo "  Running make grt..."
    if ! "$FLOW_DIR/util/docker_shell" make \
            DESIGN_CONFIG="$config" \
            DESIGN_HOME=/work/designs \
            grt 2>&1 | tee "/tmp/${tag}_make.log" | tail -5; then
        echo "  FAIL — make grt exited non-zero"
        (( fail++ )) || true
        continue
    fi

    # Extract features from detailed placement ODB
    # Resolve nickname from config (DESIGN_NICKNAME may differ from folder name)
    nickname=$(grep -m1 'DESIGN_NICKNAME' "${FLOW_DIR}/designs/${platform}/${design}/config.mk" \
               | sed 's/.*=\s*//' | tr -d '[:space:]') || nickname="$design"
    mounts=("${FLOW_DIR}/results/${platform}/${nickname}/base:/design:ro" "${CODE_DIR}:/code:ro" "${OUT_DIR}:/out")
    dp_odb="/design/3_5_place_dp.odb"
    grt_odb="/design/5_1_grt.odb"

    echo "  Extracting features..."
    if ! or_docker "$(or_openroad /code/data_collection/extract_features.py \
            --odb "$dp_odb" --out "$features_out" --grid "$GRID")" "${mounts[@]}"; then
        echo "  FAIL — feature extraction"
        (( fail++ )) || true
        continue
    fi

    echo "  Extracting labels..."
    if ! or_docker "$(or_openroad /code/data_collection/extract_labels.py \
            --odb "$grt_odb" --out "$labels_out" --grid "$GRID")" "${mounts[@]}"; then
        echo "  FAIL — label extraction"
        (( fail++ )) || true
        continue
    fi

    echo "  OK"
    (( ok++ )) || true
done

echo ""
echo "Done: $ok succeeded, $fail failed"
echo "Data in: $OUT_DIR"
