# leju-rosbag-to-rlds

Conversion utilities that turn ROS bag recordings into Open-X RLDS datasets.

## Contents

- `tools/rosbag_to_openx.py`: high-level bag → TFRecord converter (camera alignment, language annotations, metadata).
- `tfds_adapter_delivery_openx.py`: TFDS builder so the resulting data can be loaded via `tfds.load` inside the Open-X notebooks.
- `env_setup/`: scripts and notes for reproducing the CUDA/TensorFlow environment.
- `docs/FIELD_OVERVIEW.md`: Observation/Action field table that mirrors `builder.info.doc`.

See `CONVERSION_GUIDE_CN.md` for the end-to-end workflow (conversion → verification → TFDS). Use `tfds_adapter_delivery_openx.DeliveryOpenx` inside the Open-X notebooks to visualize、run inference、and train on the exported dataset.

## Docker / 环境脚本

- `docker-compose.yaml` 会将仓库根目录以及 `env_setup/` 映射到容器内 `/work` 和 `/work/env_setup`，在容器里可直接运行：
  ```bash
  bash /work/env_setup/setup_container.sh
  ```
  以一键安装 ROS1 + TensorFlow 依赖。
