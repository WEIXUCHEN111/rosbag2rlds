# Open-X Embodiment Dataset Conversion Architecture

Goal: convert `rosbag/*.bag` + sidecar JSON + URDF into an Open-X Embodiment–compatible RLDS dataset that can be loaded directly by the official notebooks (`Open_X_Embodiment_Datasets.ipynb`, `Minimal_example_for_running_inference_using_RT_1_X_TF_using_tensorflow_datasets.ipynb`, `Minimal_Training_Example.ipynb`).

## 1. Data Layout

```
raw/
  ├── rosbag/*.bag
  ├── sidecar/*.json
  └── robot/*.urdf
metadata/
  ├── camera_extrinsics.json
  ├── control_interface.json
  └── processing_log.json
tfds/
  ├── delivery_openx-train.tfrecord-00000-of-XXXXX
  └── rlds_metadata.json
open_x_embodiment/
  └── datasets/delivery_openx/...
tools/
  ├── rosbag_to_openx.py
  ├── synchronization.py
  ├── urdf_utils.py
  ├── sidecar_utils.py
  └── verify_openx_delivery.py
```

## 2. Conversion Pipeline

1. **Parsing & Synchronization (`rosbag_to_openx.py`)**
   - Read bag topics (RGB, depth, joint_cmd, sensors_data_raw, dexhand state/command, etc.).
   - Select main timeline (head RGB) and align all modalities via nearest-neighbor or interpolation (logic reused from existing writer).
   - Map joints and EEF dimensions using URDF data; ensure consistent ordering.
   - Load sidecar JSON for language instruction, skill segments, and optional clipping.

2. **RLDS Step Construction**
   - `observation/image_primary`: `/cam_h/color/image_raw/compressed`.
   - `observation/image_aux_*`: remaining cameras/depth streams with consistent naming.
   - `observation/state`: concatenated proprio + EEF state + timestamps.
   - `action/agent`: joint + EEF commands; include control-mode metadata (position/velocity/torque).
   - Episode-level metadata: bag path, device SN, task descriptions, camera intrinsics/extrinsics, control interface summary, sidecar marks.

3. **Output Artifacts**
   - TFRecord shards + `rlds_metadata.json` (episode list, split info, processing params).
   - `metadata/processing_log.json`: script CLI args, git hash, statistics (steps, clip range, dropped frames).
   - `metadata/camera_extrinsics.json`: per-camera extrinsics derived from URDF.
   - README describing task, control interface, quality checks, license.

4. **Validation (`verify_openx_delivery.py`)**
   - Load produced TFRecord, ensure schema compliance (dtype/shape, timestamps).
   - Compute quality metrics: missing frames percentage, alignment errors, action/state coverage.
   - Emit report appended to `processing_log.json`.

5. **TFDS Builder & Packaging**
   - `tfds_adapter_delivery_openx.py` (or equivalent) exposes TFDS builder following Open-X schema.
   - `open_x_embodiment/datasets/delivery_openx/builder.py` registered in repo, referencing generated TFRecord.
   - Provide `dataset_config.json`, `camera_extrinsics.json`, and README per Open-X contribution guide.
   - Optional packaging script to bundle TFRecord + metadata for distribution.

## 3. Execution Plan

1. Implement helper modules (`synchronization.py`, `sidecar_utils.py`, `urdf_utils.py`).
2. Develop `rosbag_to_openx.py`, producing TFRecord + metadata.
3. Run `verify_openx_delivery.py` to validate output and populate processing log.
4. Create TFDS builder & Open-X dataset registration files.
5. Document usage/testing instructions and run official notebooks to confirm compatibility.
