#!/usr/bin/env bash
set -euo pipefail

python - <<'PY'
import ctypes
ctypes.CDLL('libcuda.so.1')
print("libcuda loaded OK")
PY
