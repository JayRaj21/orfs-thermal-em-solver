# Shared by the extraction scripts: run a command in the OpenROAD image, as the current
# user, without network, never pulling the image. Source it; it runs nothing itself.
# The Python version of the same command line is src/container.py.
#
#   or_docker "<bash script>" host:container[:ro] ...     (inputs :ro, the one output folder writable;
#       OR_TIMEOUT=<seconds> stops it after that long, exit status 124)
#   or_openroad <script in /code> args...                 the script text for `openroad -python`
#   or_help "$@"                                          on -h/--help print the calling script's header and exit
#   or_safe_name <platform/design/tag>                    fails if the name has ':', ';', a space or '..'

OR_IMAGE="${OR_IMAGE:-openroad/orfs-ml:latest}"
# openroad goes on PATH too, because extract_irdrop_labels.py starts a second openroad itself
OPENROAD_LOOKUP='B=$(command -v openroad || echo /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad); export PATH="$(dirname "$B"):$PATH"; '

or_docker() {
    local script="$1" mount; shift
    local mounts=()
    for mount in "$@"; do mounts+=(-v "$mount"); done
    ${OR_TIMEOUT:+timeout "$OR_TIMEOUT"} docker run --rm --init --pull never --network none --user "$(id -u):$(id -g)" \
        -e PYTHONDONTWRITEBYTECODE=1 "${mounts[@]}" "$OR_IMAGE" bash -c "$script" </dev/null
}

or_openroad() {
    printf '%s$B -no_init -python -exit %s' "$OPENROAD_LOOKUP" "$(printf '%q ' "$@")"
}

or_help() {
    local arg
    for arg in "$@"; do
        if [[ "$arg" == -h || "$arg" == --help ]]; then
            sed -n '2,/^[^#]/{/^#/s/^# \{0,1\}//p}' "${BASH_SOURCE[1]}"
            exit 0
        fi
    done
}

or_safe_name() {
    [[ "$1" != *[:\;\ ]* && "$1" != *..* ]]
}

# Sets FLOW_DIR (from ORFS_FLOW_DIR), WORKSPACE_DIR, DATA_DIR and CODE_DIR (this repository's src/).
or_locate() {
    FLOW_DIR="$(cd "${ORFS_FLOW_DIR:?set ORFS_FLOW_DIR to the ORFS flow/ folder}" && pwd)"
    CODE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
    WORKSPACE_DIR="$(realpath -m "${ORFS_ML_WORKSPACE:-$CODE_DIR/../workspace}")"
    DATA_DIR="${WORKSPACE_DIR}/data"
    mkdir -p "$DATA_DIR"
}
