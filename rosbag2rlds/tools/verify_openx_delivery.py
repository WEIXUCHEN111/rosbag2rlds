#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lightweight verifier for delivery_openx RLDS exports."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict, Sequence
import sys

import numpy as np
import tensorflow as tf


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


# Required core fields (must be present)
REQUIRED_FLOAT_FIELDS = [
    "observation/state/joint_position",
    "observation/state/joint_velocity",
    "observation/state/joint_torque",
    "action/agent/joint_position",
    "action/agent/joint_velocity",
    "action/agent/joint_torque",
]

REQUIRED_IMAGE_FIELDS = [
    "observation/image_primary/encoded",
]

# Important fields (should be present for full functionality)
IMPORTANT_FLOAT_FIELDS = [
    # EEF state
    "observation/state/eef_position",
    "observation/state/eef_velocity",
    "observation/state/eef_effort",
    # TCP pose (computed via FK)
    "observation/state/tcp_position_left",
    "observation/state/tcp_position_right",
    "observation/state/tcp_orientation_left",
    "observation/state/tcp_orientation_right",
    # EEF actions
    "action/agent/eef_position",
    "action/agent/eef_velocity",
    # Open-X format actions
    "action/world_vector",
    "action/rotation_delta",
    "action/world_vector_left",
    "action/world_vector_right",
    "action/rotation_delta_left",
    "action/rotation_delta_right",
    "action/gripper_closedness_action",
    "action/terminate_episode",
]

# Important scalar fields
IMPORTANT_SCALAR_FIELDS = [
    "timestamp",
    "observation/natural_language_instruction",
    "observation/subtask_language_instruction",
]


def load_metadata(dataset_dir: Path) -> Dict:
    meta_path = dataset_dir / "rlds_metadata.json"
    if not meta_path.exists():
        raise FileNotFoundError(f"Missing metadata file: {meta_path}")
    with open(meta_path, "r", encoding="utf-8") as f:
        return json.load(f)


def resolve_shards(dataset_dir: Path, metadata: Dict) -> Sequence[Path]:
    shards = metadata.get("shards") or []
    paths = []
    for shard in shards:
        candidate = Path(shard)
        if candidate.exists():
            paths.append(candidate)
        else:
            alt = dataset_dir / Path(shard).name
            if alt.exists():
                paths.append(alt)
    if not paths:
        dataset_name = metadata.get("dataset_name", "delivery_openx")
        split = metadata.get("split", "train")
        paths = sorted(dataset_dir.glob(f"{dataset_name}-{split}.tfrecord-*"))
    if not paths:
        raise FileNotFoundError("No TFRecord shards located.")
    return paths


def verify_examples(shards: Sequence[Path], sample_steps: int) -> Dict:
    all_fields = REQUIRED_FLOAT_FIELDS + REQUIRED_IMAGE_FIELDS + IMPORTANT_FLOAT_FIELDS + IMPORTANT_SCALAR_FIELDS
    stats = {
        "checked_steps": 0,
        "missing_fields": {field: 0 for field in all_fields},
        "empty_fields": {field: 0 for field in all_fields},
        "zero_fields": {field: 0 for field in IMPORTANT_FLOAT_FIELDS},  # Track fields that are all zeros
        "field_lengths": {field: [] for field in REQUIRED_FLOAT_FIELDS},  # Track expected lengths
    }
    dataset = tf.data.TFRecordDataset([str(p) for p in shards])
    for raw in dataset.take(sample_steps):
        example = tf.train.Example()
        example.ParseFromString(raw.numpy())
        feat = example.features.feature
        
        # Check required float fields
        for field in REQUIRED_FLOAT_FIELDS:
            if field not in feat:
                stats["missing_fields"][field] += 1
            elif len(feat[field].float_list.value) == 0:
                stats["empty_fields"][field] += 1
            else:
                # Track field length for validation
                stats["field_lengths"][field].append(len(feat[field].float_list.value))
        
        # Check important float fields
        for field in IMPORTANT_FLOAT_FIELDS:
            if field not in feat:
                stats["missing_fields"][field] += 1
            elif len(feat[field].float_list.value) == 0:
                stats["empty_fields"][field] += 1
            else:
                # Check if all values are zero (common issue with FK calculator)
                values = list(feat[field].float_list.value)
                if all(abs(v) < 1e-6 for v in values):
                    stats["zero_fields"][field] += 1
        
        # Check image fields
        for field in REQUIRED_IMAGE_FIELDS:
            if field not in feat:
                stats["missing_fields"][field] += 1
            elif len(feat[field].bytes_list.value) == 0:
                stats["empty_fields"][field] += 1
        
        # Check scalar fields
        for field in IMPORTANT_SCALAR_FIELDS:
            if field not in feat:
                stats["missing_fields"][field] += 1
            elif field == "timestamp":
                if len(feat[field].int64_list.value) == 0:
                    stats["empty_fields"][field] += 1
            else:  # text fields
                if len(feat[field].bytes_list.value) == 0:
                    stats["empty_fields"][field] += 1
        
        stats["checked_steps"] += 1
    return stats


def summarize(metadata: Dict, stats: Dict) -> int:
    """
    Summarize verification results and return exit code.
    Returns: 0 if all checks pass, 1 if there are issues
    """
    print("=" * 80)
    print("Dataset Metadata:")
    print("=" * 80)
    for key in [
        "dataset_name",
        "split",
        "episode_id",
        "bag_path",
        "num_steps",
        "eef_type",
        "eef_dim",
        "num_aux_streams",
        "timeline",
    ]:
        if key in metadata:
            print(f"  {key}: {metadata[key]}")

    print("\n" + "=" * 80)
    print(f"Verification Results (sampled {stats['checked_steps']} steps):")
    print("=" * 80)
    
    has_errors = False
    
    # Check required fields
    required_issues = []
    for field in REQUIRED_FLOAT_FIELDS + REQUIRED_IMAGE_FIELDS:
        missing = stats["missing_fields"].get(field, 0)
        empty = stats["empty_fields"].get(field, 0)
        if missing > 0:
            required_issues.append(f"  ❌ {field}: MISSING in {missing}/{stats['checked_steps']} steps")
            has_errors = True
        elif empty > 0:
            required_issues.append(f"  ⚠️  {field}: EMPTY in {empty}/{stats['checked_steps']} steps")
            has_errors = True
    
    if required_issues:
        print("\n❌ REQUIRED FIELDS ISSUES (CONVERSION FAILED):")
        for issue in required_issues:
            print(issue)
    else:
        print("\n✓ All required fields are present and non-empty")
    
    # Check important fields
    important_issues = []
    for field in IMPORTANT_FLOAT_FIELDS + IMPORTANT_SCALAR_FIELDS:
        missing = stats["missing_fields"].get(field, 0)
        empty = stats["empty_fields"].get(field, 0)
        if missing > 0:
            important_issues.append(f"  ⚠️  {field}: missing in {missing}/{stats['checked_steps']} steps")
        elif empty > 0:
            important_issues.append(f"  ⚠️  {field}: empty in {empty}/{stats['checked_steps']} steps")
    
    # Check for all-zero fields (common conversion issues)
    zero_issues = []
    for field in IMPORTANT_FLOAT_FIELDS:
        zero_count = stats["zero_fields"].get(field, 0)
        if zero_count == stats["checked_steps"] and zero_count > 0:
            # All sampled steps have zero values
            if "tcp_position" in field or "tcp_orientation" in field:
                zero_issues.append(f"  ⚠️  {field}: ALL ZEROS (likely FK calculator not working)")
            elif "world_vector" in field or "rotation_delta" in field:
                zero_issues.append(f"  ⚠️  {field}: ALL ZEROS (likely computed from zero TCP poses)")
    
    if important_issues or zero_issues:
        print("\n⚠️  IMPORTANT FIELDS ISSUES:")
        for issue in important_issues + zero_issues:
            print(issue)
    
    if not important_issues and not zero_issues:
        print("\n✓ All important fields are present and non-empty")
    
    # Validate field lengths (check for dimension mismatches)
    length_issues = []
    expected_lengths = {
        "observation/state/joint_position": 28,
        "observation/state/joint_velocity": 28,
        "observation/state/joint_torque": 28,
        "action/agent/joint_position": 28,
        "action/agent/joint_velocity": 28,
        "action/agent/joint_torque": 28,
    }
    for field, expected_len in expected_lengths.items():
        lengths = stats["field_lengths"].get(field, [])
        if lengths:
            unique_lengths = set(lengths)
            if len(unique_lengths) > 1:
                length_issues.append(f"  ⚠️  {field}: inconsistent lengths {unique_lengths} (expected {expected_len})")
            elif unique_lengths and next(iter(unique_lengths)) != expected_len:
                length_issues.append(f"  ⚠️  {field}: wrong length {next(iter(unique_lengths))} (expected {expected_len})")
    
    if length_issues:
        print("\n⚠️  FIELD DIMENSION ISSUES:")
        for issue in length_issues:
            print(issue)
    
    # Summary
    total_required = len(REQUIRED_FLOAT_FIELDS) + len(REQUIRED_IMAGE_FIELDS)
    total_important = len(IMPORTANT_FLOAT_FIELDS) + len(IMPORTANT_SCALAR_FIELDS)
    print(f"\n{'=' * 80}")
    print(f"Summary: {total_required} required fields, {total_important} important fields checked")
    
    if has_errors:
        print("❌ CONVERSION VALIDATION FAILED - Required fields are missing or empty!")
        print("=" * 80)
        return 1
    elif important_issues or zero_issues or length_issues:
        print("⚠️  CONVERSION VALIDATION PASSED with warnings - Check important fields above")
        print("=" * 80)
        return 0
    else:
        print("✓ CONVERSION VALIDATION PASSED - All fields are present and valid")
        print("=" * 80)
        return 0


def main():
    ap = argparse.ArgumentParser(
        description="Verify converted delivery_openx RLDS data. "
        "Exit code: 0 = pass, 1 = required fields missing/empty"
    )
    ap.add_argument("--dataset_dir", required=True, help="Directory containing rlds_metadata.json and TFRecords.")
    ap.add_argument("--sample_steps", type=int, default=32, help="Number of steps to sample for structural checks.")
    args = ap.parse_args()

    try:
        dataset_dir = Path(args.dataset_dir).expanduser().resolve()
        metadata = load_metadata(dataset_dir)
        shards = resolve_shards(dataset_dir, metadata)
        stats = verify_examples(shards, args.sample_steps)
        exit_code = summarize(metadata, stats)
        sys.exit(exit_code)
    except FileNotFoundError as e:
        print(f"❌ ERROR: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"❌ ERROR: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
