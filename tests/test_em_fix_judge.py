import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "src", "reliability"))

import em_fix_judge as judge  # noqa: E402

VSS_DROP = 0.00325401
REPORT = {
    "finish__design_powergrid__drop__worst__net:VDD__corner:default": 0.00209236,
    "finish__design_powergrid__drop__worst__net:VSS__corner:default": VSS_DROP,
    "finish__design__instance__area": 220156,
    "finish__timing__setup__tns": -1.29205,
    "finish__timing__hold__tns": 0,
    "finish__timing__setup__ws": -0.169046,
    "finish__timing__hold__ws": 0.331289,
    "finish__timing__drv__max_slew": 0,
    "finish__timing__drv__max_cap": 0,
    "finish__timing__drv__max_fanout": 0,
    "finish__timing__drv__setup_violation_count": 21,
    "finish__timing__drv__hold_violation_count": 0,
    "finish__power__total": 0.5,
    "finish__design__die__area": 225806,
    "finish__design__instance__area__stdcell": 126107,
}
ROUTE = (
    ("detailedroute__route__net", 100),
    ("detailedroute__route__drc_errors", 7),
    ("detailedroute__route__drc_errors", 0),
    ("detailedroute__antenna__violating__nets", 3),
    ("detailedroute__antenna__violating__nets", 0),
    ("detailedroute__antenna__violating__pins", 3),
    ("detailedroute__antenna__violating__pins", 0),
)
LIMITS = {
    "per_layer": [
        {"kind": "wire", "layer": "met4", "n_over": 0, "n_near": 0, "max_usage": 0.1},
        {"kind": "via", "layer": "via4", "n_over": 0, "n_near": 95, "max_usage": 0.75},
    ],
    "per_array": {"n_over": 311},
    "undefined": [],
    "derated": [{"t_c": 105, "lowest": 1.17, "highest": 3.02}],
}
CATEGORY = "<item><category>'{}'</category><values><value>x</value></values></item>"
WARNING = "[WARNING PSM-0038] Unconnected shape on net VDD at (1um, 2um) - (3um, 4um), layer: met1."


def write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def json_pairs(pairs) -> str:
    return "{" + ", ".join(f"{json.dumps(k)}: {json.dumps(v)}" for k, v in pairs) + "}"


def lyrdb(categories) -> str:
    items = "".join(CATEGORY.format(c) for c in categories)
    return f"<?xml version='1.0'?><report-database><items>{items}</items></report-database>"


def geometry(width: float, cuts: int) -> dict:
    return {"wires": [["met4", 0, 0, width, 100], ["met5", 0, 0, 100, width], ["met1", 0, 0, 100, 0.48]],
            "vias": [{"metals": ["met4", "met5"], "n_cuts": cuts}, {"metals": ["met1", "met2"], "n_cuts": 5}]}


class Fixture:
    """A reference, a candidate that equals it apart from the grid change, and an existing build."""

    def __init__(self, root: str):
        self.flow = os.path.join(root, "flow")
        self.congestion = os.path.join(root, "congestion")
        self.base_flow = os.path.join(root, "other_flow")
        for variant, shape in (("em_ref", (1.6, 1)), ("em_wide302", (3.02, 4))):
            self.add(self.flow, variant, shape)
        self.add(self.base_flow, "base", (1.6, 1))

    def paths(self, variant: str) -> dict:
        return judge.run_paths(self.base_flow if variant == "base" else self.flow, self.congestion, judge.DESIGN, variant)

    def add(self, flow_dir: str, variant: str, shape) -> None:
        p = judge.run_paths(flow_dir, self.congestion, judge.DESIGN, variant)
        write(os.path.join(p["logs"], "6_report.json"), json.dumps(REPORT))
        write(os.path.join(p["logs"], "5_2_route.json"), json_pairs(ROUTE))
        write(os.path.join(p["logs"], "6_report.log"), "".join(judge.CONNECTED_LINE.format(n) + "\n" for n in judge.NETS))
        write(os.path.join(p["reports"], "5_route_drc.rpt"), "")
        write(os.path.join(p["reports"], "6_drc.lyrdb"), lyrdb([]))
        for name in ("6_final.odb", "6_final.def", *judge.UPSTREAM_FILES):
            write(os.path.join(p["results"], name), name)
        for code in ("make_exit", "drc_exit"):
            write(os.path.join(p["fix"], f"{variant}.{code}"), "0\n")
        write(p["grid"], json.dumps({n: {"state": "connected", "lines": []} for n in judge.NETS}))
        for suffix in ("", "_VSS", "_nopin"):
            write(os.path.join(p["em"] + suffix, "ranking.json"), json.dumps({"limits": LIMITS}))
            write(os.path.join(p["em"] + suffix, "geometry.json"), json.dumps(geometry(*shape)))
            write(os.path.join(p["em"] + suffix, "ir_report.txt"),
                  "Worstcase IR drop: 2.09e-03 V\nPercentage drop  : 0.12 %\nMaximum current: 1.0e-03 A\n")

    def report(self, key: str, value, variant="em_wide302") -> None:
        write(os.path.join(self.paths(variant)["logs"], "6_report.json"), json.dumps({**REPORT, key: value}))

    def route(self, key: str, value) -> None:
        write(os.path.join(self.paths("em_wide302")["logs"], "5_2_route.json"), json_pairs((*ROUTE, (key, value))))

    def limits(self, suffix: str, change) -> None:
        limits = json.loads(json.dumps(LIMITS))
        change(limits)
        write(os.path.join(self.paths("em_wide302")["em"] + suffix, "ranking.json"), json.dumps({"limits": limits}))

    def judge(self) -> dict:
        return judge.judge("em_ref", "em_wide302", self.flow, self.congestion, self.base_flow)


class JudgeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.fx = Fixture(tmp.name)

    def assert_rejected(self, *names):
        result = self.fx.judge()
        self.assertTrue(result["verdict"].startswith("rejected: "), result["verdict"])
        self.assertEqual(sorted(result["failing"]), sorted(names))
        for name in names:
            self.assertIn(name, result["verdict"])
        return result

    def assert_unverified(self, *names):
        result = self.fx.judge()
        self.assertTrue(result["verdict"].startswith("unverified: "), result["verdict"])
        self.assertEqual(result["failing"], [])
        for name in names:
            self.assertIn(name, result["unverified"])
            self.assertIn(name, result["verdict"])
        return result

    def test_all_equal_is_candidate(self):
        result = self.fx.judge()
        self.assertEqual((result["verdict"], result["failing"], result["unverified"]), ("candidate", [], []))
        self.assertTrue(result["drift"]["def_md5_match"])

    def test_setup_worst_slack(self):
        self.fx.report("finish__timing__setup__ws", -0.169047)
        self.assert_rejected("setup worst slack")

    def test_setup_total_negative_slack(self):
        self.fx.report("finish__timing__setup__tns", -1.29206)
        self.assert_rejected("setup total negative slack")

    def test_setup_violation_count(self):
        self.fx.report("finish__timing__drv__setup_violation_count", 22)
        self.assert_rejected("setup violation count")

    def test_hold_violation(self):
        self.fx.report("finish__timing__drv__hold_violation_count", 1)
        self.assert_rejected("hold violation count")

    def test_routing_drc(self):
        self.fx.route("detailedroute__route__drc_errors", 1)
        self.assert_rejected("routing DRC errors")

    def test_routing_drc_report_entry(self):
        write(os.path.join(self.fx.paths("em_wide302")["reports"], "5_route_drc.rpt"), "violation type: Short\n")
        self.assert_rejected("routing DRC report entries")

    def test_new_klayout_category(self):
        write(os.path.join(self.fx.paths("em_wide302")["reports"], "6_drc.lyrdb"), lyrdb(["m4.2"]))
        self.assert_rejected("KLayout DRC")

    def test_failed_drc_run_is_unverified(self):
        write(os.path.join(self.fx.paths("em_wide302")["fix"], "em_wide302.drc_exit"), "2\n")
        self.assert_unverified("KLayout DRC")

    def test_antenna(self):
        self.fx.route("detailedroute__antenna__violating__nets", 1)
        self.assert_rejected("antenna violating nets")

    def grid_state(self, variant: str, parsed: dict) -> None:
        write(self.fx.paths(variant)["grid"], json.dumps({"VDD": parsed, "VSS": {"state": "connected", "lines": []}}))

    def test_psm_warning(self):
        parsed = judge.parse_grid_log(f"{WARNING}\n{judge.CONNECTED_LINE.format('VDD')}\n", 0, "", "VDD")
        self.assertEqual(parsed, {"state": "disconnected", "lines": [WARNING]})
        self.grid_state("em_wide302", parsed)
        self.assert_unverified("VDD grid connectivity")
        write(os.path.join(self.fx.paths("em_wide302")["logs"], "6_report.log"), judge.CONNECTED_LINE.format("VSS") + "\n")
        self.assert_rejected("VDD grid connectivity")

    def test_disconnected_reference_is_said(self):
        self.grid_state("em_ref", {"state": "disconnected", "lines": [WARNING]})
        check = next(c for c in self.fx.judge()["checks"] if c["name"] == "VDD grid connectivity")
        self.assertIn("reference itself is disconnected", check["rule"])

    def test_grid_log_states(self):
        connected = judge.CONNECTED_LINE.format("VDD") + "\n"
        self.assertEqual(judge.parse_grid_log(connected, 0, None, "VDD")["state"], "connected")
        self.assertEqual(judge.parse_grid_log(connected, 0, "violation type: x", "VDD")["state"], "unverified")
        self.assertEqual(judge.parse_grid_log(connected, 1, None, "VDD")["state"], "unverified")
        self.assertEqual(judge.parse_grid_log(connected, 0, None, "VSS")["state"], "unverified")
        self.assertEqual(judge.parse_grid_log("[ERROR PSM-0069] Check connectivity failed on VDD.\n", 1, None, "VDD")["state"],
                         "disconnected")

    def test_vss_drop_flow_log(self):
        self.fx.report("finish__design_powergrid__drop__worst__net:VSS__corner:default", VSS_DROP + 1e-9)
        self.assert_rejected("VSS worst IR drop (flow log)")

    def test_vss_drop_em_run(self):
        write(os.path.join(self.fx.paths("em_wide302")["em"] + "_VSS", "ir_report.txt"),
              "Worstcase IR drop: 2.10e-03 V\nPercentage drop  : 0.12 %\nMaximum current: 1.0e-03 A\n")
        self.assert_rejected("VSS worst IR drop (EM run)")

    def test_one_more_unit_over_on_one_layer(self):
        self.fx.limits("", lambda limits: limits["per_layer"][1].update(n_over=1))
        self.assert_rejected("VDD units over limit: all layers", "VDD units over limit: via via4")

    def test_per_via_group_reading(self):
        self.fx.limits("_VSS", lambda limits: limits["per_array"].update(n_over=312))
        self.assert_rejected("VSS units over limit: per-via-group reading")

    def test_more_undefined_units(self):
        self.fx.limits("", lambda limits: limits["undefined"].append({"id": "w1", "reason": "x"}))
        self.assert_unverified("VDD units without a limit")

    def test_candidate_make_failure(self):
        write(os.path.join(self.fx.paths("em_wide302")["fix"], "em_wide302.make_exit"), "2\n")
        result = self.fx.judge()
        self.assertEqual(result["verdict"], "rejected: routing did not complete")
        self.assertIn("flow completed", result["failing"])

    def test_reference_failure_leaves_everything_unverified(self):
        write(os.path.join(self.fx.paths("em_ref")["fix"], "em_ref.make_exit"), "2\n")
        result = self.assert_unverified("flow completed")
        self.assertEqual({c["state"] for c in result["checks"]}, {"unverified"})

    def test_missing_vss_grid_check(self):
        write(self.fx.paths("em_wide302")["grid"], json.dumps({"VDD": {"state": "connected", "lines": []}}))
        self.assert_unverified("VSS grid connectivity")

    def test_conflicting_duplicate_key(self):
        write(os.path.join(self.fx.paths("em_wide302")["logs"], "6_report.json"),
              json_pairs((*REPORT.items(), ("finish__timing__setup__ws", 1.0))))
        self.assert_unverified("setup worst slack")

    def test_route_takes_last_value(self):
        values = judge.read_repeated(os.path.join(self.fx.paths("em_ref")["logs"], "5_2_route.json"))
        self.assertEqual(judge.last(values, "detailedroute__route__drc_errors"), 0)

    def test_wrong_cut_count_is_unverified(self):
        write(os.path.join(self.fx.paths("em_wide302")["em"], "geometry.json"), json.dumps(geometry(3.02, 1)))
        self.assert_unverified("VDD grid change control")

    def test_changed_floorplan_is_unverified(self):
        write(os.path.join(self.fx.paths("em_wide302")["results"], "2_3_floorplan_tapcell.odb"), "other")
        self.assert_unverified("same synthesis and floorplan files")

    def test_page_never_says_the_word(self):
        out = os.path.join(self.root, "page", "judge.html")
        result = self.fx.judge()
        for text in (judge.build_html(result), json.dumps(result), judge.__doc__):
            self.assertNotIn("safe", text.lower())
        real = judge.em_core.FLOW_DIR, judge.em_core.CONGESTION_DIR
        self.addCleanup(lambda: (setattr(judge.em_core, "FLOW_DIR", real[0]), setattr(judge.em_core, "CONGESTION_DIR", real[1])))
        judge.em_core.FLOW_DIR, judge.em_core.CONGESTION_DIR = self.fx.flow, self.fx.congestion
        with contextlib.redirect_stdout(io.StringIO()):
            judge.main(["judge", "--ref", "em_ref", "--cand", "em_wide302", "--base-flow-dir", self.fx.base_flow, "--out", out])
        with open(out) as f:
            self.assertNotIn("safe", f.read().lower())
        with open(out[:-5] + ".json") as f:
            text = f.read()
        self.assertEqual(json.loads(text)["verdict"], "candidate")
        self.assertEqual(json.loads(text)["variants"]["base_flow_dir"], os.path.basename(self.fx.base_flow))
        self.assertNotIn(self.fx.base_flow, text)


if __name__ == "__main__":
    unittest.main()
