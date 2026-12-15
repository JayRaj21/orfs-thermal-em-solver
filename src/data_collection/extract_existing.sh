#!/usr/bin/env bash
# Extract features and labels from ODB files that already exist in flow/results/.
# Skips designs where either ODB is missing.
# Usage (from the repository root, with ORFS_FLOW_DIR set): bash extract_existing.sh [GRID]
# Both extractions run through `docker run` (results/ read-only, workspace/data writable).
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/docker_lib.sh"
or_help "$@"
or_locate
GRID=${1:-64}
OUT_DIR="$DATA_DIR"

ok=0
skip=0
fail=0

# List of platform/nickname pairs to try
DESIGNS=(
    "asap7 aes"
    "nangate45 aes"
    "nangate45 adder4"
    "nangate45 dynamic_node"
    "nangate45 gcd"
    "nangate45 ibex"
    "nangate45 jpeg"
    "nangate45 swerv"
    "nangate45 tinyRocket"
    "sky130hd aes"
    "sky130hd ibex"
    "sky130hd jpeg"
    "sky130hd riscv32i"
)

for entry in "${DESIGNS[@]}"; do
    platform=$(echo "$entry" | cut -d' ' -f1)
    nickname=$(echo "$entry" | cut -d' ' -f2)
    tag="${platform}_${nickname}"

    base_dir="${FLOW_DIR}/results/${platform}/${nickname}/base"

    if [[ ! -f "${base_dir}/3_5_place_dp.odb" || ! -f "${base_dir}/5_1_grt.odb" ]]; then
        echo "SKIP $tag — missing ODB files"
        (( skip++ )) || true
        continue
    fi

    mounts=("${base_dir}:/design:ro" "${CODE_DIR}:/code:ro" "${OUT_DIR}:/out")
    feat_out="/out/${tag}_features.npz"
    label_out="/out/${tag}_labels.npz"

    echo "=== $tag ==="

    echo "  Extracting features..."
    if ! or_docker "$(or_openroad /code/data_collection/extract_features.py \
            --odb /design/3_5_place_dp.odb --out "$feat_out" --grid "$GRID")" "${mounts[@]}" 2>&1 | sed 's/^/    /'; then
        echo "  FAIL — feature extraction"
        (( fail++ )) || true
        continue
    fi

    echo "  Extracting labels..."
    if ! or_docker "$(or_openroad /code/data_collection/extract_labels.py \
            --odb /design/5_1_grt.odb --out "$label_out" --grid "$GRID")" "${mounts[@]}" 2>&1 | sed 's/^/    /'; then
        echo "  FAIL — label extraction"
        (( fail++ )) || true
        continue
    fi

    echo "  OK"
    (( ok++ )) || true
done

echo ""
echo "Done: $ok extracted, $skip skipped, $fail failed"
echo "Data written to: $OUT_DIR"
