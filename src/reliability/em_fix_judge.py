"""
Judge one power-grid change on sky130hd aes against an unchanged reference run, by the rules written in DESIGN_RUNS.md
before either was run: nothing may be worse than the reference, at the stored precision, with no tolerance. A check
without a value is unverified, never passed.

From the repository root:
  python3 src/reliability/em_fix_judge.py check-grid --tag em_ref      (needs Docker; results/ read-only)
  python3 src/reliability/em_fix_judge.py judge --ref em_ref --cand em_wide302 \
      --base-flow-dir <checkout that built the existing design>/flow

check-grid writes grid_check.log and grid_check.json (and PDNSim's error files) under
workspace/experiments/em_fix/<platform>_<design>/<tag>/. judge reads the flow's logs, reports and results, the EM
run folders, grid_check.json and the make exit codes (<tag>.make_exit, <tag>.drc_exit), and writes an HTML page and a JSON
file of the same name.
"""

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import em_core  # noqa: E402
from em_overview import STYLE, esc  # noqa: E402
from extract_em_segments import _OPENROAD, IMAGE  # noqa: E402

DESIGN = "sky130hd/aes"
BASE_VARIANT = "base"
NETS = ("VDD", "VSS")
GRID_TIMEOUT_S = 900
CONNECTED_LINE = "[INFO PSM-0040] All shapes on net {} are connected."
PSM_PROBLEM = re.compile(r"^\[(?:WARNING|ERROR) PSM-\d+\]")
TOP_VIA_METALS = ["met4", "met5"]
REF_STRAP_UM, REF_TOP_CUTS = 1.6, 1
CAND_STRAP_UM, CAND_TOP_CUTS = 3.02, 4
WIDTH_TOLERANCE_UM = 0.001
UPSTREAM_FILES = ("1_2_yosys.v", "2_3_floorplan_tapcell.odb")
TIMING_CHECKS = (
    ("setup worst slack", "finish__timing__setup__ws", "not_lower"),
    ("setup total negative slack", "finish__timing__setup__tns", "not_lower"),
    ("setup violation count", "finish__timing__drv__setup_violation_count", "not_higher"),
    ("hold worst slack", "finish__timing__hold__ws", "not_lower"),
    ("hold total negative slack", "finish__timing__hold__tns", "not_lower"),
    ("hold violation count", "finish__timing__drv__hold_violation_count", "not_higher"),
    ("max slew violations", "finish__timing__drv__max_slew", "not_higher"),
    ("max capacitance violations", "finish__timing__drv__max_cap", "not_higher"),
    ("max fan-out violations", "finish__timing__drv__max_fanout", "not_higher"),
)
ANTENNA_CHECKS = (
    ("antenna violating nets", "detailedroute__antenna__violating__nets"),
    ("antenna violating pins", "detailedroute__antenna__violating__pins"),
)
RULES = {
    "completed": "make finishes without error and 6_final.odb exists",
    "not_lower": "candidate not lower than reference",
    "not_higher": "candidate not higher than reference",
    "categories": "no category higher than reference, and no new category",
    "connected": "candidate connected, by check_power_grid and by the flow log",
    "undefined": "candidate not higher than reference, otherwise unverified",
    "control": (f"reference straps {REF_STRAP_UM:g} um with {REF_TOP_CUTS} cut per met4-met5 via, candidate "
                f"{CAND_STRAP_UM:g} um with {CAND_TOP_CUTS}, otherwise unverified"),
    "identical": "files identical in reference and candidate, otherwise unverified",
}


def run_paths(flow_dir: str, congestion_dir: str, design: str, variant: str) -> dict:
    platform, name = design.split("/")
    slug = f"{platform}_{name}"
    return {
        **{kind: os.path.join(flow_dir, kind, platform, name, variant) for kind in ("logs", "reports", "results")},
        "em": os.path.join(congestion_dir, "experiments", "em", f"{slug}_{variant}"),
        "fix": os.path.join(congestion_dir, "experiments", "em_fix", slug),
        "grid": os.path.join(congestion_dir, "experiments", "em_fix", slug, variant, "grid_check.json"),
    }


def _text(path: str):
    if not os.path.isfile(path):
        return None
    with open(path) as f:
        return f.read()


def _json(path: str):
    return em_core.read_json(path) if os.path.isfile(path) else None


def _md5(path: str):
    if not os.path.isfile(path):
        return None
    with open(path, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


def read_repeated(path: str) -> dict:
    """Every value of every key of a flat flow JSON file, which may repeat keys; empty if the file is absent."""
    values = {}

    def collect(pairs):
        for key, value in pairs:
            values.setdefault(key, []).append(value)
        return dict(pairs)

    text = _text(path)
    if text is None:
        return {}
    try:
        json.loads(text, object_pairs_hook=collect)
    except ValueError as e:
        raise SystemExit(f"{path} cannot be read as JSON ({e}); nothing was written.") from None
    return values


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return value


def agreed(values: dict, key: str):
    """A report value, or None if it is absent or the file gives the key two different values."""
    found = values.get(key, [])
    return _number(found[0]) if found and all(v == found[0] for v in found) else None


def last(values: dict, key: str):
    """The value of the final routing pass."""
    found = values.get(key, [])
    return _number(found[-1]) if found else None


def parse_grid_log(output: str, returncode: int, error_text, net: str) -> dict:
    lines = output.splitlines()
    problems = [line for line in lines if PSM_PROBLEM.match(line)]
    if problems:
        return {"state": "disconnected", "lines": problems}
    if returncode == 0 and CONNECTED_LINE.format(net) in lines and not (error_text or "").strip():
        return {"state": "connected", "lines": []}
    return {"state": "unverified", "lines": lines[-8:]}


def check_grid(design: str, tag: str, out_dir: str) -> dict:
    platform, name = design.split("/")
    em_core.refuse_protected(out_dir, "--out-dir")
    results = os.path.join(em_core.require_flow_dir(), "results", platform, name, tag)
    if not os.path.isfile(os.path.join(results, "6_final.odb")):
        raise SystemExit(f"No routed design at {results}")
    os.makedirs(out_dir, exist_ok=True)
    out_dir = os.path.abspath(out_dir)
    for stale in ("grid_check.json", "grid_check.log", *(f"{net}_grid.rpt" for net in NETS)):
        if os.path.exists(os.path.join(out_dir, stale)):
            os.remove(os.path.join(out_dir, stale))
    found, logs = {}, []
    for net in NETS:
        with open(os.path.join(out_dir, f"{net}_grid.tcl"), "w") as f:
            f.write(f"read_db /design/6_final.odb\ncheck_power_grid -net {net} -error_file /out/{net}_grid.rpt\nexit\n")
        container = f"em_grid_check_{os.getpid()}_{net}"
        cmd = [
            "docker", "run", "--rm", "--pull", "never", "--name", container, "--user", f"{os.getuid()}:{os.getgid()}",
            "-v", f"{results}:/design:ro", "-v", f"{out_dir}:/out", IMAGE,
            "bash", "-c", _OPENROAD + f"$B -no_init -exit /out/{net}_grid.tcl",
        ]
        try:
            run = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=GRID_TIMEOUT_S,
                                 stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "kill", container], check=True, timeout=60)
            raise SystemExit(f"check_power_grid on {net} did not finish in {GRID_TIMEOUT_S} s; {container} was stopped") from None
        logs.append(f"===== {net}: exit {run.returncode} =====\n{run.stdout}")
        found[net] = parse_grid_log(run.stdout, run.returncode, _text(os.path.join(out_dir, f"{net}_grid.rpt")), net)
    with open(os.path.join(out_dir, "grid_check.log"), "w") as f:
        f.write("\n".join(logs))
    with open(os.path.join(out_dir, "grid_check.json"), "w") as f:
        json.dump(found, f, indent=1)
    return found


def _exit_code(path: str):
    text = (_text(path) or "").strip()
    return int(text) if text else None


def klayout_counts(path: str):
    """Violations per category of a KLayout report database, or None if there is no report."""
    if not os.path.isfile(path):
        return None
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return None
    if root.tag != "report-database" or root.find("items") is None:
        return None
    counts = Counter()
    for item in root.find("items").findall("item"):
        counts[item.findtext("category").strip().strip("'")] += int(item.findtext("multiplicity") or 1)
    return dict(counts)


def _limits(folder: str):
    ranking = _json(os.path.join(folder, "ranking.json"))
    return (ranking or {}).get("limits")


def _over_values(limits) -> dict:
    """Units over their limit: total, per layer and per via group, and the number of units with no limit."""
    if not limits:
        return {"all layers": None, "per-via-group reading": None, "units without a limit": None}
    layers = {f"{p['kind']} {p['layer']}": p["n_over"] for p in limits["per_layer"]}
    per_array = limits["per_array"]
    return {"all layers": sum(layers.values()), **layers,
            "per-via-group reading": None if per_array is None else per_array["n_over"],
            "units without a limit": len(limits["undefined"])}


def grid_shape(geometry):
    """Strap widths of met4 and met5 and the cut counts of the met4-met5 vias, or None if any of them is absent."""
    if not geometry:
        return None
    shape = {}
    for layer in TOP_VIA_METALS:
        shape[f"{layer}_um"] = sorted({round(min(x1 - x0, y1 - y0), 3)
                                       for name, x0, y0, x1, y1 in geometry["wires"] if name == layer})
    shape["met4_met5_cuts"] = sorted({v["n_cuts"] for v in geometry["vias"] if sorted(v["metals"]) == TOP_VIA_METALS})
    return shape if all(shape.values()) else None


def _shape_is(shape, width: float, cuts: int) -> bool:
    if shape is None:
        return False
    widths = shape["met4_um"] + shape["met5_um"]
    return all(abs(w - width) <= WIDTH_TOLERANCE_UM for w in widths) and shape["met4_met5_cuts"] == [cuts]


def collect(paths: dict) -> dict:
    """Check name -> value, source and kind of rule for one variant; a value of None means there is none."""
    out = {}

    def add(name, kind, source, value):
        out[name] = {"kind": kind, "source": source, "value": value}

    variant = os.path.basename(paths["logs"])
    report = read_repeated(os.path.join(paths["logs"], "6_report.json"))
    route = read_repeated(os.path.join(paths["logs"], "5_2_route.json"))
    make_exit = _exit_code(os.path.join(paths["fix"], f"{variant}.make_exit"))
    odb = os.path.isfile(os.path.join(paths["results"], "6_final.odb"))
    add("flow completed", "completed", "<variant>.make_exit and results/6_final.odb",
        None if make_exit is None else {"make_exit": make_exit, "final_odb": odb})
    for name, key, kind in TIMING_CHECKS:
        add(name, kind, f"logs/6_report.json: {key}", agreed(report, key))
    add("routing DRC errors", "not_higher", "logs/5_2_route.json: detailedroute__route__drc_errors (last)",
        last(route, "detailedroute__route__drc_errors"))
    drc = _text(os.path.join(paths["reports"], "5_route_drc.rpt"))
    add("routing DRC report entries", "not_higher", "reports/5_route_drc.rpt: 'violation type' lines",
        None if drc is None else drc.count("violation type"))
    drc_ran = _exit_code(os.path.join(paths["fix"], f"{variant}.drc_exit")) == 0
    add("KLayout DRC", "categories", "reports/6_drc.lyrdb, with <variant>.drc_exit 0",
        klayout_counts(os.path.join(paths["reports"], "6_drc.lyrdb")) if drc_ran else None)
    for name, key in ANTENNA_CHECKS:
        add(name, "not_higher", f"logs/5_2_route.json: {key} (last)", last(route, key))
    flow_log = _text(os.path.join(paths["logs"], "6_report.log"))
    grid = _json(paths["grid"]) or {}
    for net in NETS:
        folder = paths["em"] + ("" if net == "VDD" else f"_{net}")
        state = grid.get(net, {}).get("state")
        add(f"{net} grid connectivity", "connected", "grid_check.json and logs/6_report.log (PSM-0040)",
            None if state is None and flow_log is None else
            {"check_power_grid": state, "flow_log": None if flow_log is None else CONNECTED_LINE.format(net) in flow_log.splitlines()})
        key = f"finish__design_powergrid__drop__worst__net:{net}__corner:default"
        add(f"{net} worst IR drop (flow log)", "not_higher", f"logs/6_report.json: {key}", agreed(report, key))
        ir = em_core.parse_ir_summary(os.path.join(folder, em_core.IR_REPORT))
        add(f"{net} worst IR drop (EM run)", "not_higher", f"{em_core.IR_REPORT} of the {net} EM run",
            None if ir is None else ir["worst_drop_v"])
        for what, value in _over_values(_limits(folder)).items():
            kind = "undefined" if what == "units without a limit" else "not_higher"
            label = f"{net} {what}" if what == "units without a limit" else f"{net} units over limit: {what}"
            add(label, kind, f"ranking.json of the {net} EM run: limits", value)
        add(f"{net} grid change control", "control", f"geometry.json of the {net} EM run",
            grid_shape(_json(os.path.join(folder, "geometry.json"))))
    sums = {name: _md5(os.path.join(paths["results"], name)) for name in UPSTREAM_FILES}
    add("same synthesis and floorplan files", "identical", "MD5 of results/" + " and ".join(UPSTREAM_FILES),
        sums if all(sums.values()) else None)
    return out


def _completed(value) -> bool:
    return value is not None and value["make_exit"] == 0 and value["final_odb"]


def judge_one(kind: str, ref, cand) -> str:
    """"pass", "fail" or "unverified" for one check."""
    if kind == "connected":
        if cand is None or (cand["check_power_grid"], cand["flow_log"]) not in (("connected", True), ("disconnected", False)):
            return "unverified"
        return "pass" if cand["flow_log"] else "fail"
    if kind == "completed":
        if cand is None:
            return "unverified"
        return "pass" if _completed(cand) else "fail"
    if ref is None or cand is None:
        return "unverified"
    if kind == "control":
        matches = _shape_is(ref, REF_STRAP_UM, REF_TOP_CUTS) and _shape_is(cand, CAND_STRAP_UM, CAND_TOP_CUTS)
        return "pass" if matches else "unverified"
    if kind == "identical":
        return "pass" if ref == cand else "unverified"
    if kind == "undefined":
        return "pass" if cand <= ref else "unverified"
    if kind == "categories":
        return "pass" if all(n <= ref.get(category, 0) for category, n in cand.items()) else "fail"
    if kind == "not_lower":
        return "pass" if cand >= ref else "fail"
    if kind == "not_higher":
        return "pass" if cand <= ref else "fail"
    raise ValueError(f"unknown rule {kind!r}")


def verdict_text(failing: list, unverified: list, routing_incomplete: bool) -> str:
    if routing_incomplete:
        return "rejected: routing did not complete"
    if failing:
        return "rejected: " + "; ".join(failing) + (f" (unverified: {'; '.join(unverified)})" if unverified else "")
    if unverified:
        return "unverified: " + "; ".join(unverified)
    return "candidate"


def _max_usage(limits):
    return max((p["max_usage"] for p in limits["per_layer"]), default=None) if limits else None


def _usage_readouts(folder: str, label: str) -> dict:
    limits = _limits(folder)
    layers = limits["per_layer"] if limits else None
    hot = next((d for d in (limits or {}).get("derated", []) if d["t_c"] == 105), None)
    per_array = (limits or {}).get("per_array")
    return {
        f"{label} largest usage (fraction of limit)": _max_usage(limits),
        f"{label} units at 50% or more": None if layers is None else sum(p["n_near"] + p["n_over"] for p in layers),
        f"{label} units over at 90 C": None if layers is None else sum(p["n_over"] for p in layers),
        f"{label} 105 C estimate, largest usage lowest to highest": None if hot is None else [hot["lowest"], hot["highest"]],
        f"{label} over, per-via-group reading": None if per_array is None else per_array["n_over"],
    }


def readouts(paths: dict) -> dict:
    """Figures reported beside the verdict and not judged."""
    report = read_repeated(os.path.join(paths["logs"], "6_report.json"))
    route = read_repeated(os.path.join(paths["logs"], "5_2_route.json"))
    out = {
        "total power (W)": agreed(report, "finish__power__total"),
        "routed nets": last(route, "detailedroute__route__net"),
        "standard cell area (um^2)": agreed(report, "finish__design__instance__area__stdcell"),
        "die area (um^2)": agreed(report, "finish__design__die__area"),
    }
    for net in NETS:
        folder = paths["em"] + ("" if net == "VDD" else f"_{net}")
        out.update(_usage_readouts(folder, net))
        geometry = _json(os.path.join(folder, "geometry.json"))
        out[f"{net} grid metal area (um^2, overlaps counted twice)"] = (
            None if geometry is None else sum((x1 - x0) * (y1 - y0) for _, x0, y0, x1, y1 in geometry["wires"]))
        out[f"{net} via cuts below met4"] = (
            None if geometry is None else
            sum(v["n_cuts"] for v in geometry["vias"] if sorted(v["metals"]) != TOP_VIA_METALS))
    nopin = paths["em"] + "_nopin"
    out.update(_usage_readouts(nopin, "VDD without design pin:"))
    ir = em_core.parse_ir_summary(os.path.join(nopin, em_core.IR_REPORT))
    out["VDD without design pin: worst IR drop (V)"] = None if ir is None else ir["worst_drop_v"]
    return out


def drift(ref: dict, base: dict, ref_def: str, base_def: str) -> dict:
    """How far the unchanged reference run is from the existing build."""
    sums = _md5(ref_def), _md5(base_def)
    values = []
    for name, entry in ref.items():
        now, before = entry["value"], base.get(name, {}).get("value")
        numbers = _number(now) is not None and _number(before) is not None
        values.append({"name": name, "ref": now, "base": before, "delta": now - before if numbers else None,
                       "same": None if now is None or before is None else now == before})
    return {"def_md5_match": None if None in sums else sums[0] == sums[1], "values": values}


def judge(ref: str, cand: str, flow_dir: str, congestion_dir: str, base_flow_dir: str) -> dict:
    ref_paths = run_paths(flow_dir, congestion_dir, DESIGN, ref)
    cand_paths = run_paths(flow_dir, congestion_dir, DESIGN, cand)
    base_paths = run_paths(base_flow_dir, congestion_dir, DESIGN, BASE_VARIANT)
    found = {"ref": collect(ref_paths), "cand": collect(cand_paths), "base": collect(base_paths)}
    ref_ok = _completed(found["ref"]["flow completed"]["value"])
    checks = []
    for name in dict.fromkeys([*found["ref"], *found["cand"]]):
        entries = {side: found[side].get(name, {}) for side in found}
        values = {side: entry.get("value") for side, entry in entries.items()}
        known = entries["ref"] or entries["cand"]
        rule = RULES[known["kind"]]
        if known["kind"] == "connected" and (values["ref"] or {}).get("check_power_grid") == "disconnected":
            rule += "; the reference itself is disconnected on this net"
        state = judge_one(known["kind"], values["ref"], values["cand"]) if ref_ok else "unverified"
        checks.append({"name": name, "source": known["source"], **values, "rule": rule, "state": state})
    failing = [c["name"] for c in checks if c["state"] == "fail"]
    unverified = [c["name"] for c in checks if c["state"] == "unverified"]
    sides = {"ref": readouts(ref_paths), "cand": readouts(cand_paths), "base": readouts(base_paths)}
    return {
        "verdict": verdict_text(failing, unverified, "flow completed" in failing),
        "failing": failing,
        "unverified": unverified,
        "checks": checks,
        "readouts": [{"name": name, **{side: values[name] for side, values in sides.items()}} for name in sides["ref"]],
        "drift": drift(found["ref"], found["base"], os.path.join(ref_paths["results"], "6_final.def"),
                       os.path.join(base_paths["results"], "6_final.def")),
        "variants": {"ref": ref, "cand": cand, "base_flow_dir": os.path.basename(os.path.realpath(base_flow_dir))},
    }


def _shown(value) -> str:
    if value is None:
        return "no value"
    if isinstance(value, dict):
        return ", ".join(f"{k} {_shown(v)}" for k, v in value.items()) or "none"
    if isinstance(value, list):
        return " to ".join(_shown(v) for v in value)
    return str(value)


def _table(head: list, rows: list) -> str:
    cells = "".join(f"<tr>{''.join(f'<td>{esc(v)}</td>' for v in row)}</tr>" for row in rows)
    return f"<table><tr>{''.join(f'<th>{esc(h)}</th>' for h in head)}</tr>{cells}</table>"


def build_html(result: dict) -> str:
    names = result["variants"]
    match = {True: "is byte-identical to", False: "differs from", None: "could not be compared with"}[result["drift"]["def_md5_match"]]
    return "".join([
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        f"<title>Power grid change trial</title><style>{STYLE}\ntd {{ overflow-wrap: anywhere; }}</style></head><body>",
        f"<h1>Power grid change trial: {esc(names['cand'])} against {esc(names['ref'])}</h1>",
        f"<p><strong>{esc(result['verdict'])}</strong></p>",
        "<h2>Judged checks</h2>",
        _table(["Check", "Reference", "Candidate", "Existing build", "State", "Rule", "Source"],
               [[c["name"], _shown(c["ref"]), _shown(c["cand"]), _shown(c["base"]), c["state"], c["rule"], c["source"]]
                for c in result["checks"]]),
        "<h2>Reported, not judged</h2>",
        _table(["Figure", "Reference", "Candidate", "Existing build"],
               [[r["name"], _shown(r["ref"]), _shown(r["cand"]), _shown(r["base"])] for r in result["readouts"]]),
        "<h2>Reference run against the existing build</h2>",
        f"<p>The reference 6_final.def {esc(match)} the existing one.</p>",
        _table(["Check", "Reference", "Existing build", "Difference", "Same"],
               [[v["name"], _shown(v["ref"]), _shown(v["base"]), _shown(v["delta"]), _shown(v["same"])]
                for v in result["drift"]["values"]]),
        "</body></html>",
    ])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    grid = sub.add_parser("check-grid", help="run check_power_grid on one routed design")
    grid.add_argument("--tag", required=True)
    grid.add_argument("--design", default=DESIGN)
    grid.add_argument("--out-dir", default=None)
    trial = sub.add_parser("judge", help="compare a changed run with the unchanged reference")
    trial.add_argument("--ref", required=True)
    trial.add_argument("--cand", required=True)
    trial.add_argument("--base-flow-dir", default=None, help="flow/ folder holding the existing build's logs (default ORFS_FLOW_DIR)")
    trial.add_argument("--out", default=None, help="output HTML file; the JSON file gets the same name")
    args = ap.parse_args(argv)
    if args.command == "check-grid":
        if len(args.design.split("/")) != 2:
            raise SystemExit(f"--design must be platform/design (got {args.design!r})")
        out_dir = args.out_dir or os.path.join(run_paths(em_core.require_flow_dir(), em_core.CONGESTION_DIR, args.design, args.tag)["fix"],
                                               args.tag)
        found = check_grid(args.design, args.tag, out_dir)
        states = ", ".join(f"{net} {r['state']}" for net, r in found.items())
        print(f"[em] {states} -> {out_dir}")
        return
    out = args.out or os.path.join(run_paths(em_core.require_flow_dir(), em_core.CONGESTION_DIR, DESIGN, args.cand)["fix"], "judge.html")
    if not out.endswith(".html"):
        raise SystemExit(f"--out must be an .html file (got {out})")
    json_out = out[:-len(".html")] + ".json"
    for path in (out, json_out):
        em_core.refuse_protected(path, "--out", args.base_flow_dir)
    result = judge(args.ref, args.cand, em_core.require_flow_dir(), em_core.CONGESTION_DIR, args.base_flow_dir or em_core.FLOW_DIR)
    page = build_html(result)
    data = json.dumps(result, indent=1, allow_nan=False)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(page)
    with open(json_out, "w", encoding="utf-8") as f:
        f.write(data)
    print(f"[em] {result['verdict']}\n[em] wrote {out} and {json_out}")


if __name__ == "__main__":
    sys.exit(main())
