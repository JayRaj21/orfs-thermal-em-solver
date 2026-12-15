python3 src/inference/visualize_thermal.py \
    --data-dir workspace/data \
    --checkpoint workspace/checkpoints/thermal_best.pt \
    --out thermal_report.html \
    2>&1 | tee workspace/experiments/visualize_thermal.log
