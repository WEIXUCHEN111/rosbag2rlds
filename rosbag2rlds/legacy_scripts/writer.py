#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
rlds_writer_v2_3_final.py

- 主时间线默认使用头部主摄（/cam_h/color/image_raw/compressed），可选 --timeline joint
- 读取三路 RGB & 三路 Depth（均为 CompressedImage/CompressedDepth），直接写入压缩字节，不解码
- 读取 /sensors_data_raw（q, v, tau, kp, kd）作为 state（observation）并对齐到主时间线
- 读取 /joint_cmd（q, v, tau, kp, kd）作为 action 并对齐到主时间线
- 自动检测末端类型（夹爪 leju_claw / 灵巧手 dexhand），也可 --eef 强制指定
- 相机内参 /cam_*/color/camera_info 仅写入 rlds_metadata.json（不进入每帧）
- 将 sidecar json（与 bag 同名或通过 --meta 指定）中的 marks 按 position 映射为 step 区间
- 分片写入 TFRecord（可 --compress gzip），输出 rlds_metadata.json 记录所有信息

依赖：
  - ROS Noetic (rosbag)
  - numpy
  - tensorflow (仅用 tf.train.Example/TFRecordWriter)
"""

import argparse
import json
from pathlib import Path
from typing import Dict, List, Tuple, Optional

import numpy as np
import tensorflow as tf

from tools.sidecar_utils import (
    clip_window_cover_all_marks,
    load_sidecar,
    marks_to_step_ranges,
)
from tools.synchronization import nearest_indices

try:
    import rosbag  # ROS1
except Exception as e:
    rosbag = None
    print("ERROR: rosbag is required; install ROS Noetic. Detail:", e)


# ---------------- TFRecord helpers ----------------
def _int64(v: int) -> tf.train.Feature:
    return tf.train.Feature(int64_list=tf.train.Int64List(value=[int(v)]))


def _float_list(arr) -> tf.train.Feature:
    return tf.train.Feature(float_list=tf.train.FloatList(value=[float(x) for x in arr]))


def _bytes(b: bytes) -> tf.train.Feature:
    if isinstance(b, memoryview):
        b = b.tobytes()
    return tf.train.Feature(bytes_list=tf.train.BytesList(value=[bytes(b)]))


def _str(s: str) -> tf.train.Feature:
    return _bytes(s.encode("utf-8"))


class ShardedWriter:
    """
    TFDS-compliant sharded TFRecord writer.

    Writes TFRecords with naming convention:
    {dataset_name}-{split}.tfrecord-{shard_index:05d}-of-{total_shards:05d}

    Note: Total shard count is determined after all writes are complete,
    so files are renamed in close() to include the final count.

    Best practices for shard count (as per TFDS guidelines):
    - Use 10-100 shards to balance file size and parallelism
    - Small datasets (< 1GB): 10-20 shards
    - Medium datasets (1-10GB): 20-50 shards
    - Large datasets (> 10GB): 50-100 shards
    """
    def __init__(self, out_dir: Path, dataset_name: str = "rlds_dataset",
                 split: str = "train", shard_bytes: int = 256 * 1024 * 1024,
                 compress: str = "none", min_shards: int = 10, max_shards: int = 100):
        self.out_dir = out_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        self.dataset_name = dataset_name
        self.split = split
        self.shard_bytes = int(shard_bytes)
        self.compress = compress.lower()
        self.min_shards = min_shards
        self.max_shards = max_shards
        self._writer = None
        self._cur = 0
        self._idx = 0
        self._temp_paths: List[str] = []  # Temporary paths before renaming
        self._final_paths: List[str] = []  # Final TFDS-compliant paths
        self._total_bytes_written = 0  # Track total bytes for shard calculation

    def _opts(self):
        return tf.io.TFRecordOptions(compression_type="GZIP") if self.compress == "gzip" else None

    def _open(self):
        if self._writer is not None:
            self._writer.close()
        # Use temporary naming during writing
        suffix = ".tfrecord" + (".gz" if self.compress == "gzip" else "")
        temp_path = self.out_dir / f"_temp_{self.dataset_name}-{self.split}-{self._idx:05d}{suffix}"
        self._writer = tf.io.TFRecordWriter(str(temp_path), options=self._opts())
        self._temp_paths.append(str(temp_path))
        self._idx += 1
        self._cur = 0

    def write(self, ex: tf.train.Example):
        b = ex.SerializeToString()
        if (self._writer is None) or (self._cur + len(b) > self.shard_bytes):
            self._open()
        self._writer.write(b)
        # add a small overhead to approximate record framing
        record_size = len(b) + 16
        self._cur += record_size
        self._total_bytes_written += record_size

    def close(self):
        """Close writer and rename files to TFDS-compliant format."""
        if self._writer is not None:
            self._writer.close()
            self._writer = None

        # Rename temporary files to final TFDS format
        total_shards = len(self._temp_paths)
        if total_shards == 0:
            return

        import os

        # Check if shard count is within recommended range
        if total_shards < self.min_shards:
            print(f"⚠️  Warning: Only {total_shards} shard(s) created, which is less than the recommended minimum of {self.min_shards}.")
            print(f"   Consider using a smaller --shard_bytes value to create more shards.")
            print(f"   Current: {self.shard_bytes / (1024*1024):.0f}MB per shard")
            print(f"   Suggested: {max(1, self._total_bytes_written // (self.min_shards * 1024 * 1024)):.0f}MB per shard")
        elif total_shards > self.max_shards:
            print(f"⚠️  Warning: {total_shards} shard(s) created, which exceeds the recommended maximum of {self.max_shards}.")
            print(f"   Consider using a larger --shard_bytes value to create fewer shards.")
            print(f"   Current: {self.shard_bytes / (1024*1024):.0f}MB per shard")
            print(f"   Suggested: {max(1, self._total_bytes_written // (self.max_shards * 1024 * 1024)):.0f}MB per shard")

        for idx, temp_path in enumerate(self._temp_paths):
            # TFDS format: {dataset_name}-{split}.tfrecord-{shard:05d}-of-{total:05d}
            final_name = f"{self.dataset_name}-{self.split}.tfrecord-{idx:05d}-of-{total_shards:05d}"
            if self.compress == "gzip":
                final_name += ".gz"
            final_path = self.out_dir / final_name

            # Rename temp file to final name
            os.rename(temp_path, str(final_path))
            self._final_paths.append(str(final_path))

        print(f"✅ Created {total_shards} shard(s) in TFDS format: {self.dataset_name}-{self.split}.tfrecord-*-of-{total_shards:05d}")
        print(f"   Total size: {self._total_bytes_written / (1024*1024):.2f} MB")
        print(f"   Average shard size: {self._total_bytes_written / total_shards / (1024*1024):.2f} MB")

    @property
    def paths(self) -> List[str]:
        """Return final TFDS-compliant paths (after close() is called)."""
        return list(self._final_paths) if self._final_paths else list(self._temp_paths)


# ---------------- ROS readers ----------------
def read_topic_series(bag: "rosbag.Bag", topic: str) -> Tuple[List[bytes], np.ndarray, List[str]]:
    """
    Read sensor_msgs/CompressedImage (RGB or depth). Return (bytes_list, ts_ns, fmt_list).

    Returns:
        data:      list[bytes]    原始压缩图像字节
        ts_ns:     np.ndarray     int64 纳秒级时间戳
        fmt_list:  list[str]      "jpeg" for RGB, "png" for depth

    改进点：
    1. 如果脚本里给的是 .../compressedDepth 但 bag 里实际是 .../compressed，
       会自动 fallback 到 .compressed。
    2. 根据 topic 名和 msg.format 自动区分 RGB vs 深度：
       - depth / Depth / 16UC / mono16 -> "png"
       - 其他当作 "jpeg"
    """
    data: List[bytes] = []
    ts_ns: List[int] = []
    fmt: List[str] = []

    # ---------- 自动 fallback: compressedDepth -> compressed ----------
    # 有些包里深度话题实际是 ".../compressed" 而不是 ".../compressedDepth"
    # 我们在这里尝试替换后再读，避免 0 帧的情况
    effective_topic = topic
    try:
        # bag.get_type_and_topic_info() 返回 (types, topics)
        # 其中 topics 是一个 {topic_name: info} 的字典
        available_topics = list(bag.get_type_and_topic_info()[1].keys())
        if effective_topic not in available_topics:
            if effective_topic.endswith("compressedDepth"):
                alt_topic = effective_topic.replace("compressedDepth", "compressed")
                if alt_topic in available_topics:
                    effective_topic = alt_topic
    except Exception as e:
        # 如果 rosbag 版本差异导致上面失败，不影响主流程
        print(f"  ⚠️ topic fallback check failed for {topic}: {e}")

    # ---------- 正式读取 ----------
    try:
        for top, msg, t in bag.read_messages(topics=[effective_topic]):
            b = getattr(msg, "data", None)
            if b is None:
                continue

            data.append(bytes(b))
            ts_ns.append(int(t.to_nsec()))

            # 自动判断图像属于 RGB 还是 Depth
            # 1) 根据 topic 名判断（含 depth 关键字）
            top_str = str(top)
            is_depth_by_name = ("depth" in top_str.lower()) or ("depth" in effective_topic.lower())

            # 2) 根据压缩图像的 format 字段判断（ROS CompressedImage.msg 里常带，比如 "16UC1", "mono16")
            msg_fmt = getattr(msg, "format", "")
            msg_fmt_lower = str(msg_fmt).lower()
            is_depth_by_fmt = (
                "16uc" in msg_fmt_lower or
                "mono16" in msg_fmt_lower or
                "depth" in msg_fmt_lower or
                "z16" in msg_fmt_lower
            )

            if is_depth_by_name or is_depth_by_fmt:
                fmt.append("png")   # 我们约定深度用 png 表示
            else:
                fmt.append("jpeg")  # RGB 视为 jpeg

    except Exception as e:
        print(f"  ⚠️ read_topic_series({topic}) failed: {e}")

    return data, np.array(ts_ns, np.int64), fmt


def read_joint_cmd(bag: "rosbag.Bag", topic: str = "/joint_cmd") -> Dict[str, np.ndarray]:
    """读取 /joint_cmd 作为 action (joint_q, joint_v, tau)"""
    q = []
    v = []
    tau = []
    tlist = []
    try:
        for _, msg, t in bag.read_messages(topics=[topic]):
            q.append(list(getattr(msg, "joint_q", [])))
            v.append(list(getattr(msg, "joint_v", [])))
            tau.append(list(getattr(msg, "tau", [])))
            ts = None
            if hasattr(msg, "header") and hasattr(msg.header, "stamp"):
                try:
                    ts = int(msg.header.stamp.secs) * 1_000_000_000 + int(msg.header.stamp.nsecs)
                except Exception:
                    ts = None
            if ts is None:
                ts = int(t.to_nsec())
            tlist.append(ts)
    except Exception as e:
        print(f"  ⚠️ read_joint_cmd({topic}) failed: {e}")

    return {
        "q": np.array(q, np.float32) if q else np.zeros((0, 28), np.float32),
        "v": np.array(v, np.float32) if v else np.zeros((0, 28), np.float32),
        "tau": np.array(tau, np.float32) if tau else np.zeros((0, 28), np.float32),
        "ts": np.array(tlist, np.int64),
    }


def read_sensors_data_raw(bag: "rosbag.Bag", topic: str = "/sensors_data_raw") -> Dict[str, np.ndarray]:
    """读取 /sensors_data_raw 作为 state (observation) - joint_q, joint_v, joint_torque"""
    q = []
    v = []
    tau = []
    tlist = []
    try:
        for _, msg, t in bag.read_messages(topics=[topic]):
            # sensors_data_raw 消息结构: joint_data 包含 joint_q, joint_v, joint_torque
            if hasattr(msg, "joint_data"):
                jd = msg.joint_data
                q.append(list(getattr(jd, "joint_q", [])))
                v.append(list(getattr(jd, "joint_v", [])))
                tau.append(list(getattr(jd, "joint_torque", [])))
            ts = None
            if hasattr(msg, "header") and hasattr(msg.header, "stamp"):
                try:
                    ts = int(msg.header.stamp.secs) * 1_000_000_000 + int(msg.header.stamp.nsecs)
                except Exception:
                    ts = None
            if ts is None:
                ts = int(t.to_nsec())
            tlist.append(ts)
    except Exception as e:
        print(f"  ⚠️ read_sensors_data_raw({topic}) failed: {e}")

    return {
        "q": np.array(q, np.float32) if q else np.zeros((0, 28), np.float32),
        "v": np.array(v, np.float32) if v else np.zeros((0, 28), np.float32),
        "tau": np.array(tau, np.float32) if tau else np.zeros((0, 28), np.float32),
        "ts": np.array(tlist, np.int64),
    }


# 夹爪命令/状态
def read_leju_claw_cmd(bag, topic="/leju_claw_command"):
    pos = []
    vel = []
    ts = []
    try:
        for _, msg, t in bag.read_messages(topics=[topic]):
            p = list(getattr(msg, "position", []))
            v = list(getattr(msg, "velocity", [])) if hasattr(msg, "velocity") else []
            if len(p) == 0: p = [0.0, 0.0]
            if len(p) == 1: p = [p[0], 0.0]
            if len(v) == 0: v = [0.0, 0.0]
            if len(v) == 1: v = [v[0], 0.0]
            pos.append(p[:2]); vel.append(v[:2]); ts.append(int(t.to_nsec()))
    except Exception as e:
        print(f"  ⚠️ read_leju_claw_cmd failed: {e}")
    return (np.array(pos, np.float32), np.array(vel, np.float32), np.array(ts, np.int64))


def read_leju_claw_state(bag, topic="/leju_claw_state"):
    pos = []
    vel = []
    eff = []
    ts = []
    try:
        for _, msg, t in bag.read_messages(topics=[topic]):
            p = list(getattr(msg, "position", []))
            v = list(getattr(msg, "velocity", []))
            e = list(getattr(msg, "effort", [])) if hasattr(msg, "effort") else []
            if len(p) == 0: p = [0.0, 0.0]
            if len(p) == 1: p = [p[0], 0.0]
            if len(v) == 0: v = [0.0, 0.0]
            if len(v) == 1: v = [v[0], 0.0]
            if len(e) == 0: e = [0.0, 0.0]
            if len(e) == 1: e = [e[0], 0.0]
            pos.append(p[:2]); vel.append(v[:2]); eff.append(e[:2]); ts.append(int(t.to_nsec()))
    except Exception as e:
        print(f"  ⚠️ read_leju_claw_state failed: {e}")
    return (np.array(pos, np.float32), np.array(vel, np.float32), np.array(eff, np.float32), np.array(ts, np.int64))


# 灵巧手命令/状态
def read_dexhand_cmd(bag, topic="/control_robot_hand_position"):
    """读取灵巧手指令 - 只有 position (12,)，没有 velocity 和 effort"""
    pos = []
    ts = []
    try:
        for _, msg, t in bag.read_messages(topics=[topic]):
            L = list(getattr(msg, "left_hand_position", []))
            R = list(getattr(msg, "right_hand_position", []))
            L = (L + [0.0] * 6)[:6]; R = (R + [0.0] * 6)[:6]
            pos.append(L + R)
            ts.append(int(t.to_nsec()))
    except Exception as e:
        print(f"  ⚠️ read_dexhand_cmd failed: {e}")
    return (np.array(pos, np.float32), np.array(ts, np.int64))


def read_dexhand_state(bag, topic="/dexhand/state"):
    pos = []
    vel = []
    eff = []
    ts = []
    try:
        for _, msg, t in bag.read_messages(topics=[topic]):
            p = list(getattr(msg, "position", []))
            v = list(getattr(msg, "velocity", []))
            e = list(getattr(msg, "effort", [])) if hasattr(msg, "effort") else []
            p = (p + [0.0] * 12)[:12]
            v = (v + [0.0] * 12)[:12]
            e = (e + [0.0] * 12)[:12]
            pos.append(p); vel.append(v); eff.append(e); ts.append(int(t.to_nsec()))
    except Exception as e:
        print(f"  ⚠️ read_dexhand_state failed: {e}")
    return (np.array(pos, np.float32), np.array(vel, np.float32), np.array(eff, np.float32), np.array(ts, np.int64))


def read_camera_info(bag: "rosbag.Bag", topic: str) -> Optional[dict]:
    """Read sensor_msgs/CameraInfo once; return dict or None."""
    try:
        for _, msg, _ in bag.read_messages(topics=[topic]):
            return {
                "width": int(getattr(msg, "width", 0)),
                "height": int(getattr(msg, "height", 0)),
                "K": list(getattr(msg, "K", [])),
                "D": list(getattr(msg, "D", [])),
                "R": list(getattr(msg, "R", [])),
                "P": list(getattr(msg, "P", [])),
            }
    except Exception as e:
        print(f"  ⚠️ read_camera_info({topic}) failed: {e}")
    return None


def _create_tfds_builder(out_dir: Path, dataset_name: str, metadata: Dict):
    """
    Create a standalone TFDS builder Python file that allows direct tfds.load().

    This creates a {dataset_name}.py file in the output directory that can be used
    to load the dataset with tfds.load(dataset_name, data_dir=out_dir).
    """
    builder_code = f'''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Auto-generated TFDS builder for {dataset_name} dataset.

Usage:
    import tensorflow_datasets as tfds

    # Option 1: Load directly
    ds = tfds.load('{dataset_name}', data_dir='{out_dir}')

    # Option 2: Use builder
    from {dataset_name} import {dataset_name.title().replace("_", "")}
    builder = {dataset_name.title().replace("_", "")}(data_dir='{out_dir}')
    ds = builder.as_dataset(split='{metadata.get("split", "train")}')
"""

import json
from pathlib import Path
from typing import Dict, List

import numpy as np
import tensorflow as tf
import tensorflow_datasets as tfds


class {dataset_name.title().replace("_", "")}(tfds.core.GeneratorBasedBuilder):
    """RLDS dataset: {dataset_name}"""

    VERSION = tfds.core.Version("1.0.0")
    RELEASE_NOTES = {{
        "1.0.0": "Initial release of {dataset_name} dataset."
    }}

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._meta = {{}}
        self._shards = []

    def _info(self) -> tfds.core.DatasetInfo:
        # Image feature
        image_branch = tfds.features.FeaturesDict({{
            "encoded": tfds.features.Tensor(shape=(), dtype=tf.string),
            "format": tfds.features.Text(),
        }})

        images = tfds.features.FeaturesDict({{
            "head": tfds.features.FeaturesDict({{"rgb": image_branch, "depth": image_branch}}),
            "left": tfds.features.FeaturesDict({{"rgb": image_branch, "depth": image_branch}}),
            "right": tfds.features.FeaturesDict({{"rgb": image_branch, "depth": image_branch}}),
        }})

        observation = tfds.features.FeaturesDict({{
            "images": images,
            "state": tfds.features.FeaturesDict({{
                "joint_q": tfds.features.Tensor(shape=(28,), dtype=tf.float32),
                "joint_v": tfds.features.Tensor(shape=(28,), dtype=tf.float32),
                "tau": tfds.features.Tensor(shape=(28,), dtype=tf.float32),
                "joint_kp": tfds.features.Tensor(shape=(28,), dtype=tf.float32),
                "joint_kd": tfds.features.Tensor(shape=(28,), dtype=tf.float32),
                "eef_pos": tfds.features.Tensor(shape=(12,), dtype=tf.float32),
                "eef_vel": tfds.features.Tensor(shape=(12,), dtype=tf.float32),
                "eef_effort": tfds.features.Tensor(shape=(12,), dtype=tf.float32),
            }}),
            "timestamp": tfds.features.Tensor(shape=(), dtype=tf.int64),
        }})

        action = tfds.features.FeaturesDict({{
            "joint_position": tfds.features.Tensor(shape=(28,), dtype=tf.float32),
            "joint_velocity": tfds.features.Tensor(shape=(28,), dtype=tf.float32),
            "eef_pos": tfds.features.Tensor(shape=(12,), dtype=tf.float32),
            "eef_vel": tfds.features.Tensor(shape=(12,), dtype=tf.float32),
        }})

        step_features = tfds.features.FeaturesDict({{
            "observation": observation,
            "action": action,
            "reward": tfds.features.Tensor(shape=(), dtype=tf.float32),
            "discount": tfds.features.Tensor(shape=(), dtype=tf.float32),
            "is_first": tfds.features.Tensor(shape=(), dtype=tf.bool),
            "is_last": tfds.features.Tensor(shape=(), dtype=tf.bool),
            "is_terminal": tfds.features.Tensor(shape=(), dtype=tf.bool),
        }})

        episode_metadata = tfds.features.FeaturesDict({{
            "episode_id": tfds.features.Text(),
            "bag_path": tfds.features.Text(),
            "eef_type": tfds.features.Text(),
            "eef_dim": tfds.features.Tensor(shape=(), dtype=tf.int32),
            "timeline": tfds.features.Text(),
            "num_steps": tfds.features.Tensor(shape=(), dtype=tf.int32),
            "camera_info_json": tfds.features.Text(),
            "sidecar_json": tfds.features.Text(),
        }})

        return tfds.core.DatasetInfo(
            builder=self,
            description="RLDS dataset: {dataset_name}",
            features=tfds.features.FeaturesDict({{
                "steps": tfds.features.Dataset(step_features),
                "episode_metadata": episode_metadata,
            }},
            homepage="https://github.com/google-research/rlds",
        )

    def _split_generators(self, dl_manager):
        # Load metadata
        meta_path = Path(self.data_dir) / "rlds_metadata.json"
        if meta_path.exists():
            with open(meta_path, "r", encoding="utf-8") as f:
                self._meta = json.load(f)

        # Get shard files
        self._shards = self._meta.get("shards", [])
        if not self._shards:
            dataset_name = self._meta.get("dataset_name", "{dataset_name}")
            split = self._meta.get("split", "{metadata.get('split', 'train')}")
            pattern = f"{{dataset_name}}-{{split}}.tfrecord-*"
            self._shards = [str(p) for p in sorted(Path(self.data_dir).glob(pattern))]

        split_name = self._meta.get("split", "{metadata.get('split', 'train')}")
        return {{
            split_name: self._generate_examples(self._shards)
        }}

    def _generate_examples(self, shard_paths: List[str]):
        # Group steps by episode_id
        episodes = {{}}

        for shard_path in shard_paths:
            ds = tf.data.TFRecordDataset([shard_path])
            for raw in ds:
                ex = tf.train.Example()
                ex.ParseFromString(raw.numpy())
                feat = ex.features.feature

                episode_id = feat["episode_id"].bytes_list.value[0].decode("utf-8")
                step_index = int(feat["step_index"].int64_list.value[0])

                if episode_id not in episodes:
                    episodes[episode_id] = []

                episodes[episode_id].append((step_index, ex))

        # Yield episodes
        for episode_id, steps_list in episodes.items():
            steps_list.sort(key=lambda x: x[0])
            steps = [self._parse_step(ex) for _, ex in steps_list]

            # Episode metadata
            first_ex = steps_list[0][1]
            feat = first_ex.features.feature

            episode_metadata = {{
                "episode_id": episode_id,
                "bag_path": feat.get("bag_path", feat.get("episode_id")).bytes_list.value[0].decode("utf-8") if "bag_path" in feat or "episode_id" in feat else "",
                "eef_type": self._meta.get("eef_type", "unknown"),
                "eef_dim": self._meta.get("eef_dim", 0),
                "timeline": self._meta.get("timeline", "camera"),
                "num_steps": len(steps),
                "camera_info_json": json.dumps(self._meta.get("camera_info", {{}})),
                "sidecar_json": json.dumps(self._meta.get("sidecar_meta", {{}})),
            }}

            yield episode_id, {{
                "steps": steps,
                "episode_metadata": episode_metadata,
            }}

    def _parse_step(self, ex: tf.train.Example) -> Dict:
        feat = ex.features.feature

        def _get_bytes(key):
            return feat[key].bytes_list.value[0] if key in feat else b""

        def _get_str(key):
            return _get_bytes(key).decode("utf-8") if key in feat else ""

        def _get_float_list(key, size):
            if key in feat:
                return list(feat[key].float_list.value)
            return [0.0] * size

        def _get_int(key):
            return int(feat[key].int64_list.value[0]) if key in feat else 0

        def _get_bool(key):
            return bool(_get_int(key))

        return {{
            "observation": {{
                "images": {{
                    "head": {{
                        "rgb": {{"encoded": _get_bytes("images/head/rgb/encoded"), "format": _get_str("images/head/rgb/format")}},
                        "depth": {{"encoded": _get_bytes("images/head/depth/encoded"), "format": _get_str("images/head/depth/format")}},
                    }},
                    "left": {{
                        "rgb": {{"encoded": _get_bytes("images/left/rgb/encoded"), "format": _get_str("images/left/rgb/format")}},
                        "depth": {{"encoded": _get_bytes("images/left/depth/encoded"), "format": _get_str("images/left/depth/format")}},
                    }},
                    "right": {{
                        "rgb": {{"encoded": _get_bytes("images/right/rgb/encoded"), "format": _get_str("images/right/rgb/format")}},
                        "depth": {{"encoded": _get_bytes("images/right/depth/encoded"), "format": _get_str("images/right/depth/format")}},
                    }},
                }},
                "state": {{
                    "joint_q": _get_float_list("state/joint_q", 28),
                    "joint_v": _get_float_list("state/joint_v", 28),
                    "tau": _get_float_list("state/tau", 28),
                    "joint_kp": _get_float_list("state/joint_kp", 28),
                    "joint_kd": _get_float_list("state/joint_kd", 28),
                    "eef_pos": _get_float_list("state/eef/pos", 12),
                    "eef_vel": _get_float_list("state/eef/vel", 12),
                    "eef_effort": _get_float_list("state/eef/effort", 12),
                }},
                "timestamp": _get_int("timestamp"),
            }},
            "action": {{
                "joint_position": _get_float_list("state/joint_q", 28),
                "joint_velocity": _get_float_list("state/joint_v", 28),
                "eef_pos": _get_float_list("state/eef/pos", 12),
                "eef_vel": _get_float_list("state/eef/vel", 12),
            }},
            "reward": 0.0,
            "discount": 1.0,
            "is_first": _get_bool("is_first"),
            "is_last": _get_bool("is_last"),
            "is_terminal": _get_bool("is_last"),
        }}
'''

    builder_path = out_dir / f"{dataset_name}.py"
    with open(builder_path, "w", encoding="utf-8") as f:
        f.write(builder_code)

    print(f"  Created TFDS builder: {builder_path}")


# ---------------- main ----------------
def main():
    ap = argparse.ArgumentParser(description="ROS1 bag + sidecar JSON -> RLDS-like TFRecords (camera timeline by default)")
    ap.add_argument("--bag", required=True, help="path to .bag")
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--meta", help="sidecar json; default <bag>.json")

    ap.add_argument("--dataset_name", default="rlds_dataset",
                    help="Dataset name for TFDS format (default: rlds_dataset)")
    ap.add_argument("--split", default="train",
                    help="Split name for TFDS format (default: train)")

    ap.add_argument("--timeline", choices=["camera", "joint"], default="camera",
                    help="main timeline: camera (default) or joint")
    ap.add_argument("--main_rgb_topic", default="/cam_h/color/image_raw/compressed",
                    help="RGB topic to define camera timeline when --timeline=camera")

    ap.add_argument("--rgb_topics", default="/cam_h/color/image_raw/compressed,/cam_l/color/image_raw/compressed,/cam_r/color/image_raw/compressed")
    ap.add_argument("--depth_topics", default="/cam_h/depth/image_raw/compressedDepth,/cam_l/depth/image_rect_raw/compressedDepth,/cam_r/depth/image_rect_raw/compressedDepth")
    ap.add_argument("--camera_info_topics", default="/cam_h/color/camera_info,/cam_l/color/camera_info,/cam_r/color/camera_info")

    ap.add_argument("--joint_cmd_topic", default="/joint_cmd", help="Action topic (default: /joint_cmd)")
    ap.add_argument("--sensors_data_raw_topic", default="/sensors_data_raw", help="State/observation topic (default: /sensors_data_raw)")
    ap.add_argument("--eef", choices=["auto", "leju_claw", "dexhand"], default="auto",
                    help="auto detect end-effector type, or force a specific one")

    ap.add_argument("--shard_bytes", type=int, default=256 * 1024 * 1024,
                    help="Target bytes per shard (default: 256MB). Adjust to control shard count.")
    ap.add_argument("--min_shards", type=int, default=10,
                    help="Minimum recommended number of shards (default: 10, per TFDS guidelines)")
    ap.add_argument("--max_shards", type=int, default=100,
                    help="Maximum recommended number of shards (default: 100, per TFDS guidelines)")
    ap.add_argument("--compress", choices=["none", "gzip"], default="none")
    ap.add_argument("--clip-to-marks", action="store_true",
                    help="仅在第一条标注开始与最后一条标注结束之间写出步骤")

    args = ap.parse_args()

    if rosbag is None:
        raise RuntimeError("rosbag unavailable. Please run in a ROS1 (Noetic) environment.")

    bag_path = Path(args.bag).expanduser().resolve()
    out_dir = Path(args.out).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    meta_path = Path(args.meta).expanduser().resolve() if args.meta else bag_path.with_suffix(".json")
    sidecar = load_sidecar(meta_path)

    print("=" * 80)
    print("rlds_writer_v2_3_final (TFDS-compliant)")
    print(f"Bag         : {bag_path}")
    print(f"Sidecar     : {meta_path if meta_path.exists() else '(none)'}")
    print(f"Out         : {out_dir}")
    print(f"Dataset     : {args.dataset_name}")
    print(f"Split       : {args.split}")
    print(f"Timeline    : {args.timeline} (main_rgb_topic={args.main_rgb_topic})")
    print(f"EEF mode    : {args.eef}")
    print(f"Shard       : {args.shard_bytes} bytes   Compress: {args.compress}")
    print("=" * 80)

    # Read from bag
    with rosbag.Bag(str(bag_path), "r") as bag:
        # Joint command (action)
        jc = read_joint_cmd(bag, topic=args.joint_cmd_topic)

        # Sensors data raw (state/observation)
        sdr = read_sensors_data_raw(bag, topic=args.sensors_data_raw_topic)

        # Cameras (RGB/Depth)
        rgb_topics = [t.strip() for t in args.rgb_topics.split(",") if t.strip()]
        depth_topics = [t.strip() for t in args.depth_topics.split(",") if t.strip()]
        cam: Dict[Tuple[str, str], Tuple[List[bytes], np.ndarray, List[str]]] = {}

        for t in rgb_topics:
            data, ts, fmt = read_topic_series(bag, t)
            cam[(t, "rgb")] = (data, ts, fmt)
            print(f"{t}: {len(ts)} rgb")

        for t in depth_topics:
            data, ts, fmt = read_topic_series(bag, t)
            cam[(t, "depth")] = (data, ts, fmt)
            print(f"{t}: {len(ts)} depth")

        # Camera info (metadata only)
        caminfo_topics = [t.strip() for t in args.camera_info_topics.split(",") if t.strip()]
        cam_info_map: Dict[str, Optional[dict]] = {}
        for t in caminfo_topics:
            cam_info_map[t] = read_camera_info(bag, t)

        # End-effector (auto detect or force)
        lc_pos, lc_vel, lc_ts = read_leju_claw_cmd(bag)
        ls_pos, ls_vel, ls_eff, ls_ts = read_leju_claw_state(bag)
        dx_pos, dx_ts = read_dexhand_cmd(bag)  # 灵巧手指令只有 position
        ds_pos, ds_vel, ds_eff, ds_ts = read_dexhand_state(bag)

    # Determine main timeline
    if args.timeline == "camera":
        rgb_avail = [k[0] for k in cam.keys() if k[1] == "rgb"]
        if args.main_rgb_topic not in rgb_avail:
            raise RuntimeError(f"--main_rgb_topic {args.main_rgb_topic} not present; available RGB: {rgb_avail}")
        ts_main = cam[(args.main_rgb_topic, "rgb")][1]
        n_steps = len(ts_main)
        if n_steps == 0:
            raise RuntimeError(f"No frames on {args.main_rgb_topic} for camera timeline.")
        print(f"Main timeline (camera): {args.main_rgb_topic}, steps={n_steps}")
    else:
        ts_main = jc["ts"]
        n_steps = len(ts_main)
        if n_steps == 0:
            raise RuntimeError(f"No messages on {args.joint_cmd_topic} for joint timeline.")
        print(f"Main timeline (joint): {args.joint_cmd_topic}, steps={n_steps}")

    orig_n_steps = n_steps
    clip_window = None
    if args.clip_to_marks:
        clip_window = clip_window_cover_all_marks(sidecar, n_steps)
        if clip_window:
            print(f"Clip to marks: start_step={clip_window[0]} end_step={clip_window[1]} (original steps={n_steps})")
        else:
            print("Clip to marks: 无有效 marks，保持全量写出。")
    else:
        clip_window = None

    # Build nearest index maps
    idx_map: Dict[Tuple[str, str], np.ndarray] = {}
    for (t, kind), (_, ts, _) in cam.items():
        idx_map[(t, kind)] = nearest_indices(ts, ts_main)

    # Index maps for action (joint_cmd) and state (sensors_data_raw)
    idx_joint_action = nearest_indices(jc["ts"], ts_main) if len(jc["ts"]) > 0 else None
    idx_joint_state = nearest_indices(sdr["ts"], ts_main) if len(sdr["ts"]) > 0 else None

    # End-effector selection
    eef_type = args.eef
    if eef_type == "auto":
        claw_count = max(len(lc_ts), len(ls_ts))
        dex_count = max(len(dx_ts), len(ds_ts))
        eef_type = "leju_claw" if claw_count >= dex_count else "dexhand"
    eef_dim = 2 if eef_type == "leju_claw" else 12

    # EEF index maps
    idx_lc = nearest_indices(lc_ts, ts_main) if len(lc_ts) > 0 else None
    idx_ls = nearest_indices(ls_ts, ts_main) if len(ls_ts) > 0 else None
    idx_dx = nearest_indices(dx_ts, ts_main) if len(dx_ts) > 0 else None
    idx_ds = nearest_indices(ds_ts, ts_main) if len(ds_ts) > 0 else None

    # Writer (TFDS-compliant naming)
    writer = ShardedWriter(
        out_dir,
        dataset_name=args.dataset_name,
        split=args.split,
        shard_bytes=args.shard_bytes,
        compress=args.compress,
        min_shards=args.min_shards,
        max_shards=args.max_shards
    )
    episode_id = bag_path.stem
    total = 0

    def _adjust_marks_for_window(marks_list, i_start: int, i_end: int):
        out = []
        for m in marks_list or []:
            a = int(m.get("step_start", 0)); b = int(m.get("step_end", -1))
            aa = max(a, i_start); bb = min(b, i_end)
            if bb < aa:
                continue
            m2 = dict(m)
            m2["step_start"] = int(aa - i_start)
            m2["step_end"]   = int(bb - i_start)
            out.append(m2)
        return out

    def _row(arr, jidx, i_step, dim):
        if arr is None or jidx is None or len(arr) == 0 or len(jidx) == 0:
            return [0.0] * dim
        j = int(jidx[i_step])
        if j < 0 or j >= len(arr):
            return [0.0] * dim
        row = list(arr[j])
        if len(row) < dim:
            row = row + [0.0] * (dim - len(row))
        elif len(row) > dim:
            row = row[:dim]
        return row
    # Write loop with optional clipping
    if clip_window:
        i_start, i_end = clip_window
        valid_indices = list(range(i_start, i_end + 1))
    else:
        valid_indices = list(range(n_steps))

    new_n_steps = len(valid_indices)

    for new_i, i in enumerate(valid_indices):

        is_first = 1 if new_i == 0 else 0
        is_last = 1 if new_i == new_n_steps - 1 else 0
        ts_ns = int(ts_main[i])

        feat = {
            "episode_id": _str(episode_id),
            "step_index": _int64(new_i),
            "timestamp": _int64(ts_ns),
            "is_first": _int64(is_first),
            "is_last": _int64(is_last),
            # Joint states (observation) - from sensors_data_raw
            "state/joint_q": _float_list(_row(sdr["q"], idx_joint_state, i, 28)),
            "state/joint_v": _float_list(_row(sdr["v"], idx_joint_state, i, 28)),
            "state/tau": _float_list(_row(sdr["tau"], idx_joint_state, i, 28)),
            # Joint actions - from joint_cmd
            "action/joint_q": _float_list(_row(jc["q"], idx_joint_action, i, 28)),
            "action/joint_v": _float_list(_row(jc["v"], idx_joint_action, i, 28)),
            "action/tau": _float_list(_row(jc["tau"], idx_joint_action, i, 28)),
        }

        # Camera streams (aligned, bytes + format)
        for (t, kind), (data, _, fmt) in cam.items():
            kprefix = "images/head" if "/cam_h/" in t else ("images/left" if "/cam_l/" in t else ("images/right" if "/cam_r/" in t else "images/unknown"))
            key = f"{kprefix}/" + ("rgb" if kind == "rgb" else "depth")
            idx = idx_map[(t, kind)]
            j = int(idx[i]) if len(idx) > 0 else None
            if j is None or j < 0 or j >= len(data):
                continue
            feat[f"{key}/encoded"] = _bytes(data[j])
            feat[f"{key}/format"] = _str(fmt[j])

        # End-effector (conditional) - 统一填充到 12 维以匹配 schema
        if eef_type == "leju_claw":
            # 夹爪 command: position(2), velocity(2) - 填充到 12 维
            if len(lc_ts) > 0:
                pos_2d = _row(lc_pos, idx_lc, i, 2)
                vel_2d = _row(lc_vel, idx_lc, i, 2)
                feat["action/eef/pos"] = _float_list(pos_2d + [0.0] * 10)  # 2 -> 12
                feat["action/eef/vel"] = _float_list(vel_2d + [0.0] * 10)  # 2 -> 12
            # 夹爪 state: position(2), velocity(2), effort(2) - 填充到 12 维
            if len(ls_ts) > 0:
                pos_2d = _row(ls_pos, idx_ls, i, 2)
                vel_2d = _row(ls_vel, idx_ls, i, 2)
                eff_2d = _row(ls_eff, idx_ls, i, 2)
                feat["state/eef/pos"] = _float_list(pos_2d + [0.0] * 10)  # 2 -> 12
                feat["state/eef/vel"] = _float_list(vel_2d + [0.0] * 10)  # 2 -> 12
                feat["state/eef/effort"] = _float_list(eff_2d + [0.0] * 10)  # 2 -> 12
        else:  # dexhand
            # 灵巧手 command: 只有 position(12)，没有 velocity 和 effort
            if len(dx_ts) > 0:
                feat["action/eef/pos"] = _float_list(_row(dx_pos, idx_dx, i, 12))
                feat["action/eef/vel"] = _float_list([0.0] * 12)  # 灵巧手指令无 velocity
            # 灵巧手 state: position(12), velocity(12), effort(12)
            if len(ds_ts) > 0:
                feat["state/eef/pos"] = _float_list(_row(ds_pos, idx_ds, i, 12))
                feat["state/eef/vel"] = _float_list(_row(ds_vel, idx_ds, i, 12))
                feat["state/eef/effort"] = _float_list(_row(ds_eff, idx_ds, i, 12))

        ex = tf.train.Example(features=tf.train.Features(feature=feat))
        writer.write(ex)
        total += 1
        if new_i % 1000 == 0:
            print(f"  wrote {new_i}/{new_n_steps}")

    writer.close()

    # Metadata & marks
    marks = marks_to_step_ranges(sidecar, orig_n_steps)
    if clip_window:
        i_start, i_end = clip_window
        marks = _adjust_marks_for_window(marks, i_start, i_end)
        n_steps = (i_end - i_start + 1)

    # camera_info map为更友好的键（head/left/right）
    def ki(topic: str) -> str:
        if "/cam_h/" in topic:
            return "head"
        if "/cam_l/" in topic:
            return "left"
        if "/cam_r/" in topic:
            return "right"
        return topic

    camera_info_meta = {}
    for t, info in cam_info_map.items():
        camera_info_meta[ki(t)] = info

    meta_out = {
        "dataset_name": args.dataset_name,
        "split": args.split,
        "bag_path": str(bag_path),
        "episode_id": episode_id,
        "timeline": args.timeline,
        "main_rgb_topic": args.main_rgb_topic,
        "num_steps": int(n_steps),
        "rgb_topics": rgb_topics,
        "depth_topics": depth_topics,
        "joint_cmd_topic": args.joint_cmd_topic,  # action topic
        "sensors_data_raw_topic": args.sensors_data_raw_topic,  # state/observation topic
        "eef_type": eef_type,
        "eef_dim": eef_dim,
        "eef_topics": {
            "cmd": "/leju_claw_command" if eef_type == "leju_claw" else "/control_robot_hand_position",
            "state": "/leju_claw_state" if eef_type == "leju_claw" else "/dexhand/state",
        },
        "num_shards": len(writer.paths),
        "shards": writer.paths,
        "compress": args.compress,
        "shard_bytes": int(args.shard_bytes),
        "sidecar_meta_path": str(meta_path) if meta_path.exists() else None,
        "sidecar_meta": sidecar or None,
        "marks_by_step": marks,
        "camera_info": camera_info_meta,  # 仅在 metadata 中保留
    }

    if clip_window:
        meta_out["clip_window"] = {
            "orig_num_steps": int(orig_n_steps),
            "start_step": int(clip_window[0]),
            "end_step": int(clip_window[1])
        }
    with open(out_dir / "rlds_metadata.json", "w", encoding="utf-8") as f:
        json.dump(meta_out, f, ensure_ascii=False, indent=2)

    # Create TFDS dataset_builder.py for direct tfds.load() support
    # NOTE: Commented out - using tfds_adapter.py with download_and_prepare() instead
    # _create_tfds_builder(out_dir, args.dataset_name, meta_out)

    print("\n✅ Done.")
    print(f"  Steps written: {total}")
    print(f"  Shards      : {len(writer.paths)}")
    print(f"  Metadata    : {out_dir/'rlds_metadata.json'}")
    print(f"\n📦 TFDS Dataset ready!")
    print(f"  Dataset name: {args.dataset_name}")
    print(f"  Load with   : tfds.load('{args.dataset_name}', data_dir='{out_dir}')")


if __name__ == "__main__":
    main()
