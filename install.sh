#!/usr/bin/env bash
# Install XInterface, with everything it needs, in one Python environment.
#
# Usage:  bash install.sh [--venv DIR] [--without-mace]
#
#   --venv DIR       environment to create or update (default: ~/venvs/xinterface)
#   --without-mace   leave out PyTorch, MACE and TorchSim, needed only to run the
#                    calculations with a machine-learned potential
#
# PYTHON names the interpreter that creates the environment (default: python3.12).
# The versions are those of the lock files in envs/install, checked by hash. Run the
# script again after an update of the source code: only what has changed is installed.
set -euo pipefail

usage() { sed -n '4,8p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }
fail() { echo "install.sh: $*" >&2; exit 1; }

VENV=$HOME/venvs/xinterface
MACE=yes
while [ $# -gt 0 ]; do
    case $1 in
        --venv) [ $# -ge 2 ] || fail "--venv needs a directory"; VENV=$2; shift 2 ;;
        --without-mace) MACE=no; shift ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; fail "unknown option $1" ;;
    esac
done
REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
LOCKS=$REPO/envs/install

[ "$(uname -s)-$(uname -m)" = Linux-x86_64 ] || fail "only Linux on x86_64 is supported"
PYTHON=${PYTHON:-python3.12}
command -v "$PYTHON" > /dev/null || fail "$PYTHON not found: load the module of Python 3.12, or give its path as PYTHON=/path/to/python3.12 bash install.sh"
"$PYTHON" -c 'import sys; sys.exit(sys.version_info[:2] != (3, 12))' || fail "Python 3.12 is required, $PYTHON is $("$PYTHON" -V 2>&1)"

# The modules of a cluster may set paths that would hide the packages installed here.
unset PYTHONPATH PYTHONHOME
export PYTHONNOUSERSITE=1

if [ ! -x "$VENV/bin/python" ]; then
    echo "== Environment: $VENV"
    "$PYTHON" -m venv "$VENV"
fi
VENV=$(cd "$VENV" && pwd)
"$VENV/bin/python" -c 'import sys; sys.exit(sys.version_info[:2] != (3, 12))' || fail "$VENV was made with another version of Python: give a new directory with --venv"
# matplotlib 3.9.1 was withdrawn from PyPI for its Windows files only: pip warns, the Linux
# files are the tested ones.
pip() { "$VENV/bin/python" -m pip --disable-pip-version-check --no-cache-dir "$@"; }

if [ "$MACE" = yes ]; then
    echo "== Packages of XInterface and MACE (about 3.6 GB to download: it takes some minutes)"
    pip install --quiet --require-hashes --extra-index-url https://download.pytorch.org/whl/cu126 -r "$LOCKS/complete.lock"
else
    echo "== Packages of XInterface"
    pip install --quiet --require-hashes -r "$LOCKS/workflow.lock"
fi

echo "   (the warning of pip on matplotlib concerns Windows only)"

echo "== XInterface"
pip install --quiet --no-index --no-deps --no-build-isolation -e "$REPO"
pip check
"$VENV/bin/xinterface" --version

if [ "$MACE" = yes ]; then
    echo "== Check of the packages of MACE"
    "$VENV/bin/python" -W ignore -c 'import atombatch, cuequivariance_torch, mace, torch, torch_sim, warp'
    # Reference coefficients of the optional dispersion correction.
    D3=$VENV/share/xinterface/dftd3_parameters.pt
    if [ ! -f "$D3" ]; then
        echo "== Coefficients of DFT-D3"
        mkdir -p "$(dirname "$D3")"
        "$VENV/bin/python" -I "$REPO/xinterface/engines/mlip/d3_tables.py" "$D3" || {
            rm -f "$D3"
            echo "install.sh: the coefficients of DFT-D3 could not be prepared. They are needed only for" \
                 "mlip.dispersion: run this script again to retry." >&2
        }
    fi
fi

echo
echo "XInterface is installed. Activate the environment with"
echo "    source $VENV/bin/activate"
