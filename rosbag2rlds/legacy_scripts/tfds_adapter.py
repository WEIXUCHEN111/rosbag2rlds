#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Auto-generated TFDS builder for delivery dataset.

Usage:
    import tensorflow_datasets as tfds
    from delivery import Delivery

    # Option 1: Use builder with source_dir (where TFRecord files are located)
    builder = Delivery(source_dir='/path/to/source/data')
    builder.download_and_prepare()  # Prepares the dataset
    ds = builder.as_dataset(split='train')

    # Option 2: Specify both source_dir and data_dir
    # source_dir: where the raw TFRecord files are located
    # data_dir: where to store the prepared TFDS dataset
    builder = Delivery(
        source_dir='/path/to/source/data',
        data_dir='/path/to/prepared/data'
    )
    builder.download_and_prepare()
    ds = builder.as_dataset(split='train')
"""

import json
from pathlib import Path
from typing import Dict, List

import tensorflow as tf
import tensorflow_datasets as tfds


class Delivery(tfds.core.GeneratorBasedBuilder):
    """RLDS dataset: delivery"""

    VERSION = tfds.core.Version("1.0.0")
    RELEASE_NOTES = {
        "1.0.0": "Initial release of delivery dataset."
    }

    def __init__(self, **kwargs):
        # Extract source_dir before passing to super().__init__
        self._source_dir = kwargs.pop('source_dir', None)
        super().__init__(**kwargs)
        self._meta = {}
        self._shards = []

    def _info(self) -> tfds.core.DatasetInfo:
        # Image feature
        image_branch = tfds.features.FeaturesDict({
            "encoded": tfds.features.Tensor(shape=(), dtype=tf.string),
            "format": tfds.features.Text(),
        })

        images = tfds.features.FeaturesDict({
            "head": tfds.features.FeaturesDict({"rgb": image_branch, "depth": image_branch}),
            "left": tfds.features.FeaturesDict({"rgb": image_branch, "depth": image_branch}),
            "right": tfds.features.FeaturesDict({"rgb": image_branch, "depth": image_branch}),
        })

        observation = tfds.features.FeaturesDict({
            "images": images,
            "state": tfds.features.FeaturesDict({
                "joint_q": tfds.features.Tensor(shape=(28,), dtype=tf.float32),
                "joint_v": tfds.features.Tensor(shape=(28,), dtype=tf.float32),
                "tau": tfds.features.Tensor(shape=(28,), dtype=tf.float32),
                "eef_pos": tfds.features.Tensor(shape=(12,), dtype=tf.float32),
                "eef_vel": tfds.features.Tensor(shape=(12,), dtype=tf.float32),
                "eef_effort": tfds.features.Tensor(shape=(12,), dtype=tf.float32),
            }),
            "timestamp": tfds.features.Tensor(shape=(), dtype=tf.int64),
        })

        action = tfds.features.FeaturesDict({
            "joint_q": tfds.features.Tensor(shape=(28,), dtype=tf.float32),
            "joint_v": tfds.features.Tensor(shape=(28,), dtype=tf.float32),
            "tau": tfds.features.Tensor(shape=(28,), dtype=tf.float32),
            "eef_pos": tfds.features.Tensor(shape=(12,), dtype=tf.float32),
            "eef_vel": tfds.features.Tensor(shape=(12,), dtype=tf.float32),
        })

        step_features = tfds.features.FeaturesDict({
            "observation": observation,
            "action": action,
            "reward": tfds.features.Tensor(shape=(), dtype=tf.float32),
            "discount": tfds.features.Tensor(shape=(), dtype=tf.float32),
            "is_first": tfds.features.Tensor(shape=(), dtype=tf.bool),
            "is_last": tfds.features.Tensor(shape=(), dtype=tf.bool),
            "is_terminal": tfds.features.Tensor(shape=(), dtype=tf.bool),
        })

        episode_metadata = tfds.features.FeaturesDict({
            "episode_id": tfds.features.Text(),
            "bag_path": tfds.features.Text(),
            "eef_type": tfds.features.Text(),
            "eef_dim": tfds.features.Tensor(shape=(), dtype=tf.int32),
            "timeline": tfds.features.Text(),
            "num_steps": tfds.features.Tensor(shape=(), dtype=tf.int32),
            "camera_info_json": tfds.features.Text(),
            "sidecar_json": tfds.features.Text(),
        })

        return tfds.core.DatasetInfo(
            builder=self,
            description="RLDS dataset: delivery",
            features=tfds.features.FeaturesDict({
                "steps": tfds.features.Dataset(step_features),
                "episode_metadata": episode_metadata,
            }),
            homepage="https://github.com/google-research/rlds",
        )

    def _split_generators(self, dl_manager):
        # Determine source directory (where raw TFRecord files are located)
        if self._source_dir:
            source_dir = Path(self._source_dir)
        else:
            # Default to data_dir (for backward compatibility)
            source_dir = Path(self.data_dir)
        
        # Load metadata
        meta_path = source_dir / "rlds_metadata.json"
        if meta_path.exists():
            with open(meta_path, "r", encoding="utf-8") as f:
                self._meta = json.load(f)

        # Get shard files
        self._shards = []
        shard_paths_from_meta = self._meta.get("shards", [])
        
        if shard_paths_from_meta:
            # Try to resolve shard paths from metadata
            for shard_path in shard_paths_from_meta:
                p = Path(shard_path)
                if p.exists():
                    # Absolute path exists as-is
                    self._shards.append(str(p))
                else:
                    # Try relative to source_dir
                    relative_path = source_dir / p.name
                    if relative_path.exists():
                        self._shards.append(str(relative_path))
        
        # Fall back to globbing if no valid shards found
        if not self._shards:
            dataset_name = self._meta.get("dataset_name", "delivery")
            split = self._meta.get("split", "train")
            pattern = f"{dataset_name}-{split}.tfrecord-*"
            self._shards = [str(p) for p in sorted(source_dir.glob(pattern))]

        split_name = self._meta.get("split", "train")
        return {
            split_name: self._generate_examples(self._shards)
        }

    def _generate_examples(self, shard_paths: List[str]):
        # Group steps by episode_id
        episodes: Dict[str, List] = {}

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

            episode_metadata = {
                "episode_id": episode_id,
                "bag_path": feat.get("bag_path", feat.get("episode_id")).bytes_list.value[0].decode("utf-8") if "bag_path" in feat or "episode_id" in feat else "",
                "eef_type": self._meta.get("eef_type", "unknown"),
                "eef_dim": self._meta.get("eef_dim", 0),
                "timeline": self._meta.get("timeline", "camera"),
                "num_steps": len(steps),
                "camera_info_json": json.dumps(self._meta.get("camera_info", {})),
                "sidecar_json": json.dumps(self._meta.get("sidecar_meta", {})),
            }

            yield episode_id, {
                "steps": steps,
                "episode_metadata": episode_metadata,
            }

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

        return {
            "observation": {
                "images": {
                    "head": {
                        "rgb": {"encoded": _get_bytes("images/head/rgb/encoded"), "format": _get_str("images/head/rgb/format")},
                        "depth": {"encoded": _get_bytes("images/head/depth/encoded"), "format": _get_str("images/head/depth/format")},
                    },
                    "left": {
                        "rgb": {"encoded": _get_bytes("images/left/rgb/encoded"), "format": _get_str("images/left/rgb/format")},
                        "depth": {"encoded": _get_bytes("images/left/depth/encoded"), "format": _get_str("images/left/depth/format")},
                    },
                    "right": {
                        "rgb": {"encoded": _get_bytes("images/right/rgb/encoded"), "format": _get_str("images/right/rgb/format")},
                        "depth": {"encoded": _get_bytes("images/right/depth/encoded"), "format": _get_str("images/right/depth/format")},
                    },
                },
                "state": {
                    "joint_q": _get_float_list("state/joint_q", 28),
                    "joint_v": _get_float_list("state/joint_v", 28),
                    "tau": _get_float_list("state/tau", 28),
                    "eef_pos": _get_float_list("state/eef/pos", 12),
                    "eef_vel": _get_float_list("state/eef/vel", 12),
                    "eef_effort": _get_float_list("state/eef/effort", 12),
                },
                "timestamp": _get_int("timestamp"),
            },
            "action": {
                "joint_q": _get_float_list("action/joint_q", 28),
                "joint_v": _get_float_list("action/joint_v", 28),
                "tau": _get_float_list("action/tau", 28),
                "eef_pos": _get_float_list("action/eef/pos", 12),
                "eef_vel": _get_float_list("action/eef/vel", 12),
            },
            "reward": 0.0,
            "discount": 1.0,
            "is_first": _get_bool("is_first"),
            "is_last": _get_bool("is_last"),
            "is_terminal": _get_bool("is_last"),
        }
