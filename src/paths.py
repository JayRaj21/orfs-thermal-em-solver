"""Where the tools find the ORFS flow checkout and where they keep their own data.

flow_dir()      the ORFS flow/ folder (platforms, designs, results): --flow-dir, else $ORFS_FLOW_DIR
workspace()     the folder holding data/, checkpoints/ and experiments/: --workspace, else
                $ORFS_ML_WORKSPACE, else <repo>/workspace
data_dir(), checkpoints_dir(), experiments_dir()   the workspace subfolders
"""
import os

FLOW_ENV = "ORFS_FLOW_DIR"
WORKSPACE_ENV = "ORFS_ML_WORKSPACE"
REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def flow_dir(cli_value=None, required=True):
    value = cli_value or os.environ.get(FLOW_ENV)
    if value:
        return os.path.realpath(value)
    if required:
        raise SystemExit(f"Set {FLOW_ENV} to the ORFS flow/ folder (or pass --flow-dir); no flow folder was given.")
    return None


def workspace(cli_value=None):
    return os.path.realpath(cli_value or os.environ.get(WORKSPACE_ENV) or os.path.join(REPO_DIR, "workspace"))


def data_dir(cli_value=None):
    return os.path.join(workspace(cli_value), "data")


def checkpoints_dir(cli_value=None):
    return os.path.join(workspace(cli_value), "checkpoints")


def experiments_dir(cli_value=None):
    return os.path.join(workspace(cli_value), "experiments")


FLOW_PROTECTED = ("results", "platforms", "designs")


def protected_dirs(flow=None, workspace_dir=None):
    flow = flow if flow is not None else flow_dir(required=False)
    workspace_dir = workspace_dir or workspace()
    roots = [(flow, FLOW_PROTECTED)] if flow else []
    roots.append((workspace_dir, ("data", "checkpoints")))
    return tuple(os.path.join(root, name) for root, names in roots for name in names)
