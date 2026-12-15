"""The `docker run` command line for the tools that run OpenROAD (or HotSpot) in the image.

Inputs are mounted read-only, the one output folder is writable, and the container gets
no network. The image is $OR_IMAGE, else openroad/orfs-ml:latest. It is never pulled.
The shell version of the same command is src/data_collection/docker_lib.sh.

run_command(mounts, script)   the argument list for subprocess
openroad_script(script, args) shell text that runs a Python script under `openroad -python`
input_mounts(files)           read-only mounts for the folders that hold the given host files
host_path(path)               a path given as /work/<x> (the old in-container name) becomes <flow folder>/<x>
run_extractor(...)            run one script in the image over some host input files, into a new scratch folder
run_named(...)                run a command with a container name; on timeout the container is killed, then the timeout is raised
"""
import os
import shlex
import shutil
import subprocess
import tempfile

import paths

IMAGE_ENV = "OR_IMAGE"
DEFAULT_IMAGE = "openroad/orfs-ml:latest"
CODE_MOUNT = "/code"
# openroad goes on PATH too, because extract_irdrop_labels.py starts a second openroad itself
OPENROAD_LOOKUP = (
    "B=$(command -v openroad || echo /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad); "
    'export PATH="$(dirname "$B"):$PATH"; '
)


def image():
    return os.environ.get(IMAGE_ENV, DEFAULT_IMAGE)


def run_command(mounts, script, name=None):
    """mounts: (host folder, container folder, writable) triples. A ':' in either folder would change what -v means."""
    cmd = ["docker", "run", "--rm", "--init", "--pull", "never", "--network", "none",
           "--user", f"{os.getuid()}:{os.getgid()}", "-e", "PYTHONDONTWRITEBYTECODE=1"]
    if name:
        cmd += ["--name", name]
    for host, inside, writable in mounts:
        host = os.path.abspath(host)
        for folder in (host, inside):
            if ":" in folder:
                raise ValueError(f"cannot mount {folder!r}: a folder name with ':' is not supported by docker -v")
        cmd += ["-v", f"{host}:{inside}" + ("" if writable else ":ro")]
    return cmd + [image(), "bash", "-c", script]


def run_named(mounts, script, name, timeout, **kwargs):
    """subprocess.run of the container `name`. After a timeout the container is killed too, because killing the
    docker client leaves it running; the timeout is then raised."""
    try:
        return subprocess.run(run_command(mounts, script, name), timeout=timeout, stdin=subprocess.DEVNULL, **kwargs)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "kill", name], check=True, timeout=60)
        raise


def openroad_script(script, args):
    return OPENROAD_LOOKUP + "$B -no_init -python -exit " + " ".join(shlex.quote(str(a)) for a in [script, *args])


def input_mounts(files):
    """Mount the folder of each input file at /in0, /in1, ...; return (mounts, container paths in order)."""
    folders, inside = [], []
    for path in files:
        folder, name = os.path.split(os.path.realpath(path))
        if folder not in folders:
            folders.append(folder)
        inside.append(f"/in{folders.index(folder)}/{name}")
    return [(folder, f"/in{i}", False) for i, folder in enumerate(folders)], inside


def host_path(path):
    """--odb, --spef and --liberty used to be paths inside the container, where the flow folder was /work."""
    if path.startswith("/work/"):
        return os.path.join(paths.flow_dir(), path[len("/work/"):])
    return path


def run_extractor(script, inputs, build_args, out_name):
    """Run /code/<script> on host input files. build_args(container inputs, container output) gives its
    arguments. Returns the host path of the output, which is in a new scratch folder the caller removes."""
    mounts, inside = input_mounts(inputs)
    scratch = tempfile.mkdtemp(prefix="orfs_extract_")
    mounts += [(os.path.join(paths.REPO_DIR, "src"), CODE_MOUNT, False), (scratch, "/out", True)]
    command = run_command(mounts, openroad_script(f"{CODE_MOUNT}/{script}", build_args(inside, f"/out/{out_name}")))
    result = subprocess.run(command, stdin=subprocess.DEVNULL)
    host_out = os.path.join(scratch, out_name)
    if result.returncode != 0 or not os.path.exists(host_out):
        shutil.rmtree(scratch)
        raise RuntimeError(f"{script} failed (exit {result.returncode}); no {host_out}")
    return host_out
