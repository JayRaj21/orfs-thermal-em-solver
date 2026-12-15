"""The docker command lines built by src/container.py and the extraction scripts. Docker is never run:
subprocess.run is mocked in Python, and a fake `docker` program that records its arguments stands in for the shell scripts."""
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

_HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.realpath(os.path.join(_HERE, "..", "src"))
for sub in ("", "inference", "models", "training", "reliability", "data_collection"):
    sys.path.insert(0, os.path.join(SRC, sub))

import container  # noqa: E402
import em_core  # noqa: E402
import em_fix_judge  # noqa: E402
import extract_em_segments  # noqa: E402
import extract_power_estimate  # noqa: E402
import power_input_eval  # noqa: E402
import predict_irdrop  # noqa: E402
import predict_thermal  # noqa: E402


class TestRunCommand(unittest.TestCase):
    def test_flags_and_mounts(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OR_IMAGE", None)
            cmd = container.run_command([("/a/b", "/design", False), ("/c", "/out", True)], "echo hi")
        self.assertEqual(cmd[:2], ["docker", "run"])
        self.assertEqual(cmd[cmd.index("--pull") + 1], "never")
        self.assertEqual(cmd[cmd.index("--network") + 1], "none")
        self.assertEqual(cmd[cmd.index("--user") + 1], f"{os.getuid()}:{os.getgid()}")
        self.assertIn("/a/b:/design:ro", cmd)
        self.assertIn("/c:/out", cmd)
        self.assertEqual(cmd[-4:], ["openroad/orfs-ml:latest", "bash", "-c", "echo hi"])
        for forbidden in ("pull", "build", "compose"):
            self.assertNotIn(forbidden, cmd[1:2])

    def test_image_override(self):
        with mock.patch.dict(os.environ, {"OR_IMAGE": "other/image:1"}):
            self.assertEqual(container.run_command([], "x")[-4], "other/image:1")

    def test_openroad_script_quotes_arguments(self):
        text = container.openroad_script("/code/x.py", ["--odb", "/in0/a b.odb"])
        self.assertTrue(text.endswith("$B -no_init -python -exit /code/x.py --odb '/in0/a b.odb'"))

    def test_input_mounts_share_a_folder(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as e:
            files = [os.path.join(d, "a.odb"), os.path.join(d, "a.spef"), os.path.join(e, "x.lib")]
            mounts, inside = container.input_mounts(files)
            self.assertEqual(inside, ["/in0/a.odb", "/in0/a.spef", "/in1/x.lib"])
            self.assertEqual(mounts, [(os.path.realpath(d), "/in0", False), (os.path.realpath(e), "/in1", False)])

    def test_old_container_paths_become_host_paths(self):
        with tempfile.TemporaryDirectory() as flow, mock.patch.dict(os.environ, {"ORFS_FLOW_DIR": flow}):
            self.assertEqual(container.host_path("/work/results/p/d/base/3_place.odb"),
                             os.path.join(os.path.realpath(flow), "results/p/d/base/3_place.odb"))
            self.assertEqual(container.host_path("/elsewhere/x.odb"), "/elsewhere/x.odb")

    def test_name_is_added_only_when_given(self):
        self.assertNotIn("--name", container.run_command([], "x"))
        cmd = container.run_command([], "x", name="job1")
        self.assertEqual(cmd[cmd.index("--name") + 1], "job1")

    def test_a_colon_in_a_mount_is_refused(self):
        with self.assertRaises(ValueError) as cm:
            container.run_command([("/a:b", "/design", False)], "x")
        self.assertIn("/a:b", str(cm.exception))
        with self.assertRaises(ValueError):
            container.run_command([("/a", "/de:sign", False)], "x")


class TestRunNamed(unittest.TestCase):
    def test_timeout_kills_the_named_container_and_raises(self):
        calls = []

        def run(cmd, **kwargs):
            calls.append((cmd, kwargs))
            if len(calls) == 1:
                raise subprocess.TimeoutExpired(cmd, 5)
            return subprocess.CompletedProcess(cmd, 0)

        with mock.patch.object(container.subprocess, "run", side_effect=run):
            with self.assertRaises(subprocess.TimeoutExpired):
                container.run_named([], "x", "job1", 5)
        self.assertEqual(calls[0][0][calls[0][0].index("--name") + 1], "job1")
        self.assertEqual(calls[0][1]["timeout"], 5)
        self.assertEqual(calls[1][0], ["docker", "kill", "job1"])

    def test_no_kill_when_the_run_finishes(self):
        with mock.patch.object(container.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
            container.run_named([], "x", "job1", 5)
        self.assertEqual(run.call_count, 1)


def fake_docker(written):
    """A subprocess.run that records the command and writes the named file into the /out mount."""
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        out = next(m for m in cmd if m.endswith(":/out")).split(":")[0]
        for name in written:
            open(os.path.join(out, name), "w").close()
        return subprocess.CompletedProcess(cmd, 0)

    return run, calls


class TestPredictors(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.odb = os.path.join(self.tmp.name, "3_place.odb")
        open(self.odb, "w").close()

    def test_thermal_features_command(self):
        run, calls = fake_docker(["features.npz"])
        with mock.patch.object(container.subprocess, "run", side_effect=run):
            out = predict_thermal._extract_features_from_odb(self.odb, 64)
        self.addCleanup(lambda: __import__("shutil").rmtree(os.path.dirname(out)))
        cmd = calls[0]
        self.assertIn(f"{os.path.realpath(self.tmp.name)}:/in0:ro", cmd)
        self.assertIn(f"{SRC}:/code:ro", cmd)
        self.assertTrue(out.endswith("features.npz") and os.path.exists(out))
        script = cmd[-1]
        self.assertIn("/code/data_collection/extract_features.py --odb /in0/3_place.odb --out /out/features.npz --grid 64", script)
        self.assertNotIn("docker_shell", " ".join(cmd))

    def test_thermal_power_command(self):
        run, calls = fake_docker(["power_estimate.npz"])
        with mock.patch.object(container.subprocess, "run", side_effect=run):
            out = predict_thermal._extract_power_from_odb(self.odb)
        self.addCleanup(lambda: __import__("shutil").rmtree(os.path.dirname(out)))
        self.assertIn("/code/data_collection/extract_power_estimate.py --odb /in0/3_place.odb --out /out/power_estimate.npz", calls[0][-1])

    def test_failed_extraction_is_an_error(self):
        with mock.patch.object(container.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)):
            with self.assertRaises(RuntimeError):
                predict_thermal._extract_features_from_odb(self.odb, 64)

    def test_irdrop_commands_map_odb_spef_and_liberty(self):
        spef = os.path.join(self.tmp.name, "6_final.spef")
        lib_dir = tempfile.mkdtemp(dir=self.tmp.name)
        libs = [os.path.join(lib_dir, "a.lib"), os.path.join(lib_dir, "b.lib")]
        for f in [spef, *libs]:
            open(f, "w").close()
        args = mock.Mock(odb=self.odb, spef=spef, liberty=libs, grid=64, net="VDD", voltage=1.1)
        run, calls = fake_docker(["features.npz", "irdrop_labels.npz"])
        with mock.patch.object(container.subprocess, "run", side_effect=run):
            feat, irdrop = predict_irdrop._extract_from_odb(args)
        for p in (feat, irdrop):
            self.addCleanup(lambda p=p: __import__("shutil").rmtree(os.path.dirname(p)))
        self.assertEqual(len(calls), 2)
        script = calls[1][-1]
        self.assertIn("--odb /in0/3_place.odb --out /out/irdrop_labels.npz --grid 64 --net VDD --voltage 1.1 "
                      "--spef /in0/6_final.spef --liberty /in1/a.lib /in1/b.lib", script)
        self.assertIn(f"{os.path.realpath(lib_dir)}:/in1:ro", calls[1])


class TestDockerCallers(unittest.TestCase):
    """Every script that starts the image does it without network, without pulling, and with a name it can kill."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = os.path.realpath(self.tmp.name)
        self.flow = os.path.join(root, "flow")
        self.out = os.path.join(root, "out")
        os.makedirs(os.path.join(self.flow, "platforms", "nangate45"))
        results = os.path.join(self.flow, "results", "nangate45", "gcd", "base")
        os.makedirs(results)
        for name in ("6_final.odb", "6_final.sdc"):
            open(os.path.join(results, name), "w").close()
        patcher = mock.patch.dict(os.environ, {"ORFS_FLOW_DIR": self.flow})
        patcher.start()
        self.addCleanup(patcher.stop)
        flow_dir = mock.patch.object(em_core, "FLOW_DIR", self.flow)
        flow_dir.start()
        self.addCleanup(flow_dir.stop)
        self.calls = []
        self.returncode = 1

    def fake_run(self, cmd, **kwargs):
        self.calls.append(cmd)
        return subprocess.CompletedProcess(cmd, self.returncode, "", "")

    def assert_hardened(self, cmd):
        self.assertEqual(cmd[:2], ["docker", "run"])
        self.assertEqual(cmd[cmd.index("--pull") + 1], "never")
        self.assertEqual(cmd[cmd.index("--network") + 1], "none")
        self.assertIn("--name", cmd)

    def test_extract_em_segments(self):
        with mock.patch.object(container.subprocess, "run", side_effect=self.fake_run), self.assertRaises(SystemExit):
            extract_em_segments.run_design("nangate45/gcd", "base", "VDD", self.out)
        self.assert_hardened(self.calls[0])
        self.assertEqual(oct(os.stat(self.out).st_mode & 0o777), "0o755")

    def test_extract_em_segments_timeout_kills_the_container(self):
        def run(cmd, **kwargs):
            self.calls.append(cmd)
            if len(self.calls) == 1:
                raise subprocess.TimeoutExpired(cmd, 3600)
            return subprocess.CompletedProcess(cmd, 0)

        with mock.patch.object(container.subprocess, "run", side_effect=run), self.assertRaises(subprocess.TimeoutExpired):
            extract_em_segments.run_design("nangate45/gcd", "base", "VDD", self.out)
        name = self.calls[0][self.calls[0].index("--name") + 1]
        self.assertEqual(self.calls[1], ["docker", "kill", name])

    def test_em_fix_judge_grid_check(self):
        with mock.patch.object(container.subprocess, "run", side_effect=self.fake_run):
            em_fix_judge.check_grid("nangate45/gcd", "base", self.out)
        self.assertEqual(len(self.calls), 2)
        for cmd in self.calls:
            self.assert_hardened(cmd)

    def test_power_estimate_backfill(self):
        data = os.path.join(self.tmp.name, "data")
        os.makedirs(data)
        self.returncode = 0
        with mock.patch.object(container.subprocess, "run", side_effect=self.fake_run), \
                mock.patch.object(extract_power_estimate.os, "getcwd", return_value=self.flow):
            extract_power_estimate.backfill(data)
        self.assert_hardened(self.calls[0])

    def test_power_input_eval_repro(self):
        data = os.path.join(self.tmp.name, "data")
        os.makedirs(data)
        args = type("Args", (), {"data_dir": data})()
        with mock.patch.object(container.subprocess, "run", side_effect=self.fake_run), mock.patch.dict(os.environ, {"OR_IMAGE": "other/image:1"}):
            power_input_eval.stage_repro(args, {"gates": {}})
        self.assert_hardened(self.calls[0])
        self.assertIn("other/image:1", self.calls[0])


class TestShellScripts(unittest.TestCase):
    """The batch scripts, run against a fake `docker` that records its arguments."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = os.path.realpath(self.tmp.name)
        self.flow = os.path.join(root, "flow")
        self.workspace = os.path.join(root, "ws")
        self.log = os.path.join(root, "docker.log")
        os.makedirs(os.path.join(self.flow, "results/p/d/base"))
        open(os.path.join(self.flow, "results/p/d/base/3_place.odb"), "w").close()
        os.makedirs(os.path.join(root, "bin"))
        fake = os.path.join(root, "bin", "docker")
        with open(fake, "w") as f:
            f.write(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{self.log}"\n')
        os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
        self.env = dict(os.environ, PATH=f"{root}/bin:{os.environ['PATH']}", ORFS_FLOW_DIR=self.flow,
                        ORFS_ML_WORKSPACE=self.workspace)
        self.env.pop("OR_IMAGE", None)

    def test_thermal_batch_mounts_and_never_calls_docker_shell(self):
        script = os.path.join(SRC, "data_collection", "extract_thermal_batch.sh")
        done = subprocess.run(["bash", script, "--timeout", "30"], env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        with open(self.log) as f:
            lines = f.read().splitlines()
        self.assertEqual(len(lines), 2)
        for line in lines:
            self.assertIn("run --rm --init --pull never --network none --user", line)
            self.assertIn(f"-v {self.flow}/results/p/d/base:/design:ro", line)
            self.assertIn(f"-v {SRC}:/code:ro", line)
            self.assertIn(f"-v {self.workspace}/data:/out", line)
            self.assertIn("openroad/orfs-ml:latest bash -c", line)
            self.assertIn("--odb /design/3_place.odb", line)
        self.assertIn("/code/data_collection/extract_features.py --odb /design/3_place.odb --out /out/p_d_base_features.npz", lines[0])
        self.assertIn("/code/data_collection/extract_thermal_labels.py", lines[1])
        self.assertIn("/out/p_d_base_thermal_labels.npz", lines[1])

    def test_scripts_no_longer_use_docker_shell(self):
        for name in ("extract_thermal_batch.sh", "extract_irdrop_batch.sh", "extract_existing.sh"):
            with open(os.path.join(SRC, "data_collection", name)) as f:
                self.assertNotIn("util/docker_shell", f.read(), name)


if __name__ == "__main__":
    unittest.main()
