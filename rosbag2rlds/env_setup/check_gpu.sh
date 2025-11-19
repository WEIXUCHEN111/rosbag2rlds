 #!/usr/bin/env bash
set -euo pipefail

python - <<'PY'
import tensorflow as tf
print("TF version:", tf.__version__)
print("Physical GPUs:", tf.config.list_physical_devices('GPU'))
PY
