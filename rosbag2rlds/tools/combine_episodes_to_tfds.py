#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Combine multiple episode directories into a single TFDS dataset."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]  # leju/
PROJECT_ROOT = REPO_ROOT.parent  # midlle-east/

# Add both paths to sys.path for imports
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Import TFDS builder (located in tools directory)
try:
    from leju.tools.tfds_builder_delivery_openx import DeliveryOpenxBuilder
except ImportError:
    # Try direct import if running from tools directory
    try:
        from tfds_builder_delivery_openx import DeliveryOpenxBuilder
    except ImportError:
        raise ImportError(
            "Could not import DeliveryOpenxBuilder. "
            "Please ensure tfds_builder_delivery_openx.py is in the leju/tools/ directory."
        )


def _relative_to(path: Path, base: Path) -> str:
    """Return path relative to base when possible."""
    try:
        return str(path.resolve().relative_to(base.resolve()))
    except Exception:
        return str(path.resolve())


def collect_episodes(output_dir: Path) -> List[Dict]:
    """
    Collect all episode directories and their TFRecord files.
    
    Args:
        output_dir: Directory containing episode subdirectories
        
    Returns:
        List of episode dictionaries with metadata and shard files
    """
    episodes = []
    
    for episode_dir in sorted(output_dir.iterdir()):
        if not episode_dir.is_dir():
            continue
        
        meta_path = episode_dir / "rlds_metadata.json"
        if not meta_path.exists():
            print(f"⚠️  Skipping {episode_dir.name}: no rlds_metadata.json found")
            continue
        
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
        except Exception as e:
            print(f"⚠️  Skipping {episode_dir.name}: failed to read metadata: {e}")
            continue
        
        # Collect shard files
        shards = []
        shard_paths_from_meta = meta.get("shards", [])
        
        if shard_paths_from_meta:
            for shard_path_str in shard_paths_from_meta:
                shard_path = Path(shard_path_str)
                # Try absolute path first
                if shard_path.exists():
                    shards.append(shard_path)
                else:
                    # Try relative to episode directory
                    rel_path = episode_dir / shard_path.name
                    if rel_path.exists():
                        shards.append(rel_path)
                    else:
                        print(f"⚠️  Warning: Shard not found: {shard_path_str} (episode: {episode_dir.name})")
        
        # Fallback: glob pattern if no shards found in metadata
        if not shards:
            dataset_name = meta.get("dataset_name", "delivery_openx")
            split = meta.get("split", "train")
            pattern = f"{dataset_name}-{split}.tfrecord-*"
            shards = sorted(episode_dir.glob(pattern))
        
        if not shards:
            print(f"⚠️  Skipping {episode_dir.name}: no TFRecord shards found")
            continue
        
        episodes.append({
            "episode_id": meta.get("episode_id", episode_dir.name),
            "dir": episode_dir,
            "shards": shards,
            "metadata": meta,
        })
    
    return episodes


def merge_tfrecords(
    episodes: List[Dict],
    merged_dir: Path,
    dataset_name: str = "delivery_openx",
    split: str = "train",
) -> tuple[Path, List[str]]:
    """
    Copy all TFRecord files to target directory and renumber them.
    
    Args:
        episodes: List of episode dictionaries
        merged_dir: Root directory for merged dataset
        dataset_name: Dataset name for file naming
        split: Split name (e.g., "train")
        
    Returns:
        Tuple of (train_dir, list of new shard paths as strings)
    """
    # Create target directory structure
    train_dir = merged_dir / dataset_name / "1.0.0" / split
    train_dir.mkdir(parents=True, exist_ok=True)
    
    # Collect all shard files
    all_shards = []
    for episode in episodes:
        all_shards.extend(episode["shards"])
    
    total_shards = len(all_shards)
    print(f"📦 Found {total_shards} shard files from {len(episodes)} episodes")
    
    # Copy and renumber files
    new_shards = []
    for idx, shard_path in enumerate(all_shards):
        # Check if compressed
        is_gzipped = shard_path.suffix == ".gz"
        
        # Generate new filename
        new_name = f"{dataset_name}-{split}.tfrecord-{idx:05d}-of-{total_shards:05d}"
        if is_gzipped:
            new_name += ".gz"
        
        new_path = train_dir / new_name
        
        # Verify source file exists
        if not shard_path.exists():
            raise FileNotFoundError(
                f"Source shard file does not exist: {shard_path}\n"
                f"  Episode: {episodes[idx // len(episodes[0]['shards'])]['episode_dir'] if episodes else 'unknown'}"
            )
        
        # Copy file (real file, not symlink)
        try:
            shutil.copy2(shard_path, new_path)
            # Verify copy succeeded
            if not new_path.exists():
                raise RuntimeError(f"Copy failed: {new_path} does not exist after copy")
            if new_path.stat().st_size == 0:
                raise RuntimeError(f"Copied file is empty: {new_path}")
            if new_path.stat().st_size != shard_path.stat().st_size:
                raise RuntimeError(
                    f"File size mismatch after copy: "
                    f"source={shard_path.stat().st_size}, dest={new_path.stat().st_size}"
                )
            
            # Use relative path from merged_dir for metadata
            rel_path = new_path.relative_to(merged_dir)
            new_shards.append(str(rel_path))
            
            if (idx + 1) % 100 == 0:
                print(f"  Copied {idx + 1}/{total_shards} shards...")
        except Exception as e:
            print(f"❌ Failed to copy {shard_path} -> {new_path}: {e}")
            raise
    
    # Final verification: check all files exist
    missing_files = []
    for rel_path_str in new_shards:
        full_path = merged_dir / rel_path_str
        if not full_path.exists():
            missing_files.append(str(full_path))
    
    if missing_files:
        raise RuntimeError(
            f"Verification failed: {len(missing_files)} files are missing after copy:\n"
            + "\n".join(f"  - {f}" for f in missing_files[:5])
        )
    
    print(f"✅ Copied all {total_shards} shard files to {train_dir}")
    print(f"   Verified: All {len(new_shards)} files exist and are non-empty")
    return train_dir, new_shards


def create_unified_metadata(
    episodes: List[Dict],
    merged_dir: Path,
    shards: List[str],
    dataset_name: str = "delivery_openx",
    split: str = "train",
) -> Dict:
    """
    Create unified metadata file (only common config, not episode-specific metadata).
    
    Args:
        episodes: List of episode dictionaries
        merged_dir: Root directory for merged dataset
        shards: List of shard paths (relative to merged_dir)
        dataset_name: Dataset name
        split: Split name
        
    Returns:
        Unified metadata dictionary
    """
    if not episodes:
        raise ValueError("No episodes provided")
    
    # Use first episode's metadata as base (for common config)
    base_meta = episodes[0]["metadata"].copy()
    
    # Check for eef_type consistency
    eef_types = set(ep.get("metadata", {}).get("eef_type", "unknown") for ep in episodes)
    if len(eef_types) > 1:
        print(f"⚠️  Warning: Multiple eef_type values found: {eef_types}")
        print(f"   Using first episode's eef_type: {base_meta.get('eef_type')}")
    
    # Create unified metadata
    unified_meta = {
        "dataset_name": dataset_name,
        "split": split,
        "num_episodes": len(episodes),
        "num_shards": len(shards),
        "shards": shards,  # Relative paths from merged_dir
        
        # Common configuration (from first episode)
        "timeline": base_meta.get("timeline", "camera"),
        "main_rgb_topic": base_meta.get("main_rgb_topic", ""),
        "rgb_topics": base_meta.get("rgb_topics", []),
        "depth_topics": base_meta.get("depth_topics", []),
        "num_aux_streams": base_meta.get("num_aux_streams", 0),
        "joint_cmd_topic": base_meta.get("joint_cmd_topic", ""),
        "sensors_data_raw_topic": base_meta.get("sensors_data_raw_topic", ""),
        "eef_type": base_meta.get("eef_type", "unknown"),
        "eef_dim": base_meta.get("eef_dim", 12),
        "compress": base_meta.get("compress", "none"),
        "shard_bytes": base_meta.get("shard_bytes", 268435456),
        
        # Note: Episode-specific metadata (camera_info, sidecar_meta, marks_by_step)
        # is stored in TFRecord files' episode_metadata fields, not here.
    }
    
    # Write unified metadata to root directory
    meta_path = merged_dir / "rlds_metadata.json"
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(unified_meta, f, ensure_ascii=False, indent=2)
    
    print(f"✅ Created unified metadata: {meta_path}")
    return unified_meta


def check_episode_id_conflicts(episodes: List[Dict]) -> Dict[str, List[str]]:
    """
    Check for episode ID conflicts.
    
    Args:
        episodes: List of episode dictionaries
        
    Returns:
        Dictionary mapping episode_id to list of episode directories
    """
    episode_id_map = {}
    for episode in episodes:
        episode_id = episode["episode_id"]
        if episode_id not in episode_id_map:
            episode_id_map[episode_id] = []
        episode_id_map[episode_id].append(episode["dir"].name)
    
    conflicts = {eid: dirs for eid, dirs in episode_id_map.items() if len(dirs) > 1}
    return conflicts


def generate_tfds_format(
    merged_dir: Path,
    split: str = "train",
    desired_num_shards: Optional[int] = None,
) -> tuple[DeliveryOpenxBuilder, Dict[str, object]]:
    """Run download_and_prepare and export TFDS artifacts into merged_dir."""

    print(f"\n🔄 Generating TFDS standard format...")
    print(f"   Source directory (merged_dir): {merged_dir}")

    target_train_dir = merged_dir / "delivery_openx" / "1.0.0" / split
    if not target_train_dir.exists():
        raise RuntimeError(
            f"Split directory does not exist: {target_train_dir}\n"
            f"This should have been created by merge_tfrecords()."
        )

    tfrecord_files = list(target_train_dir.glob("*.tfrecord*"))
    if not tfrecord_files:
        raise RuntimeError(
            f"No TFRecord files found in {target_train_dir}\n"
            f"Files should have been copied by merge_tfrecords()."
        )

    print(f"   ✓ Verified {len(tfrecord_files)} RLDS shards exist in {target_train_dir}")

    import tensorflow_datasets as tfds

    builder = DeliveryOpenxBuilder(source_dir=str(merged_dir))
    print(f"   TFDS builder will generate into cache: {builder.data_dir}")

    download_config = tfds.download.DownloadConfig(
        download_mode=tfds.download.GenerateMode.FORCE_REDOWNLOAD,
        register_checksums=False,
        manual_dir=str(merged_dir),
    )
    print("   TFDS offline mode enabled:")
    print(f"     manual_dir={download_config.manual_dir}")

    try:
        print(f"   Generating TFDS format files via download_and_prepare()...")
        builder.download_and_prepare(download_config=download_config)
        print(f"   ✓ TFDS generation completed")
    except Exception as e:
        import traceback

        print(f"❌ Error during download_and_prepare(): {e}")
        traceback.print_exc()
        raise RuntimeError(f"Failed to generate TFDS format: {e}") from e

    export_info = builder.export_static_tfds(
        merged_dir,
        split=split,
        clean_target=True,
        desired_num_shards=desired_num_shards,
    )
    target_dir = Path(export_info["tfds_dir"])
    target_split_dir = Path(export_info["split_dir"])
    print(f"   ✓ Copied TFDS metadata to: {target_dir}")
    print(f"   ✓ Replaced RLDS shards with TFDS shards in: {target_split_dir}")

    dataset_info_path = target_dir / "dataset_info.json"
    if not dataset_info_path.exists():
        raise RuntimeError(
            f"TFDS did not generate dataset_info.json at expected location: {dataset_info_path}"
        )

    with open(dataset_info_path, "r", encoding="utf-8") as f:
        dataset_info = json.load(f)

    if "splits" in dataset_info:
        for split_info in dataset_info["splits"]:
            split_name = split_info.get("name") or split
            if "filepathTemplate" in split_info:
                template = split_info["filepathTemplate"]
                prefix = f"{split_name}/"
                if not template.startswith(prefix):
                    split_info["filepathTemplate"] = f"{prefix}{template}"
                    print(f"   ✓ Fixed filepathTemplate for '{split_name}': {template} -> {prefix}{template}")

            split_dir_path = target_dir / split_name
            if not split_dir_path.exists():
                continue

            actual_shard_files = sorted(split_dir_path.glob("*.tfrecord*"))
            num_shards = len(actual_shard_files)
            current_shard_lengths = split_info.get("shardLengths", [])

            if len(current_shard_lengths) != num_shards and num_shards > 0:
                print(
                    f"   ⚠️  shardLengths mismatch for '{split_name}': "
                    f"{len(current_shard_lengths)} vs {num_shards}. Recounting..."
                )
                import tensorflow as tf

                shard_lengths = []
                for shard_file in actual_shard_files:
                    try:
                        episode_ids = set()
                        dataset = tf.data.TFRecordDataset([str(shard_file)])
                        for raw in dataset:
                            example = tf.train.Example()
                            example.ParseFromString(raw.numpy())
                            feat = example.features.feature
                            episode_id = feat["episode_id"].bytes_list.value[0].decode("utf-8")
                            episode_ids.add(episode_id)
                        shard_lengths.append(str(len(episode_ids)))
                        print(f"      {shard_file.name}: {len(episode_ids)} episodes")
                    except Exception as e:
                        print(f"      ⚠️  Error reading {shard_file.name}: {e}")
                        if current_shard_lengths:
                            avg = sum(int(x) for x in current_shard_lengths) // len(current_shard_lengths)
                            shard_lengths.append(str(max(1, avg)))
                        else:
                            shard_lengths.append("1")

                if len(shard_lengths) == num_shards:
                    split_info["shardLengths"] = shard_lengths
                    print(
                        f"   ✓ Updated shardLengths for '{split_name}' -> {num_shards} entries"
                    )
                else:
                    print(f"   ⚠️  Unable to recompute shardLengths for '{split_name}', keeping original")

    with open(dataset_info_path, "w", encoding="utf-8") as f:
        json.dump(dataset_info, f, indent=2, ensure_ascii=False)
    print(f"   ✓ dataset_info.json synchronized with TFDS artifacts")

    return builder, export_info


def combine_episodes_to_tfds(
    output_dir: Path,
    merged_dir: Optional[Path] = None,
    dataset_name: str = "delivery_openx",
    split: str = "train",
    skip_tfds_generation: bool = False,
) -> Path:
    """
    Combine all episode directories into a single TFDS dataset.
    
    Args:
        output_dir: Directory containing episode subdirectories
        merged_dir: Output directory for merged dataset (default: output_dir / f"{dataset_name}_merged")
        dataset_name: Dataset name
        split: Split name
        skip_tfds_generation: If True, skip download_and_prepare() call
        
    Returns:
        Path to merged dataset directory
    """
    if merged_dir is None:
        merged_dir = output_dir.parent / f"{dataset_name}_merged"
    
    print(f"=" * 80)
    print(f"Combining Episodes to TFDS Dataset")
    print(f"=" * 80)
    print(f"Input directory: {output_dir}")
    print(f"Output directory: {merged_dir}")
    print(f"Dataset name: {dataset_name}")
    print(f"Split: {split}")
    print()
    
    # Step 1: Collect all episodes
    print("Step 1: Collecting episodes...")
    episodes = collect_episodes(output_dir)
    if not episodes:
        raise ValueError(f"No valid episodes found in {output_dir}")
    print(f"✅ Found {len(episodes)} episodes")
    num_episodes = len(episodes)
    
    # Check for episode ID conflicts
    conflicts = check_episode_id_conflicts(episodes)
    if conflicts:
        print(f"\n⚠️  Warning: Found {len(conflicts)} episode ID conflicts:")
        for episode_id, dirs in conflicts.items():
            print(f"   Episode ID '{episode_id}' appears in: {dirs}")
        print(f"   Note: This is OK if episode metadata is stored in TFRecord files.")
    
    # Step 2: Merge TFRecord files
    print(f"\nStep 2: Merging TFRecord files...")
    train_dir, shards = merge_tfrecords(episodes, merged_dir, dataset_name, split)
    print(f"✅ Merged {len(shards)} shard files into {train_dir}")
    source_shards = list(shards)

    desired_tfds_shards = len(source_shards)
    if num_episodes > 0:
        desired_tfds_shards = min(desired_tfds_shards, num_episodes)
    desired_tfds_shards = max(1, desired_tfds_shards)
    print(f"   Target TFDS shards: {desired_tfds_shards}")

    # Step 3: Create unified metadata
    print(f"\nStep 3: Creating unified metadata...")
    unified_meta = create_unified_metadata(episodes, merged_dir, shards, dataset_name, split)
    metadata_path = merged_dir / "rlds_metadata.json"

    # Step 4: Generate TFDS standard format
    tfds_export_info = None
    if not skip_tfds_generation:
        print(f"\nStep 4: Generating TFDS standard format...")
        builder, tfds_export_info = generate_tfds_format(
            merged_dir,
            split=split,
            desired_num_shards=desired_tfds_shards,
        )

        if tfds_export_info:
            tfds_train_dir = Path(tfds_export_info["split_dir"])
            train_dir = tfds_train_dir

            unified_meta["source_shards"] = source_shards
            unified_meta["tfds_shards"] = tfds_export_info.get("tfds_shards", [])
            unified_meta["tfds_dataset_dir"] = _relative_to(Path(tfds_export_info["tfds_dir"]), merged_dir)
            unified_meta["tfds_split_dir"] = _relative_to(tfds_train_dir, merged_dir)
            unified_meta["tfds_metadata_files"] = tfds_export_info.get("metadata_files", [])
            unified_meta["tfds_version"] = tfds_export_info.get("version")
            unified_meta["tfds_dataset_name"] = tfds_export_info.get("dataset_name")
            unified_meta["shards"] = tfds_export_info.get("tfds_shards", [])

            with open(metadata_path, "w", encoding="utf-8") as f:
                json.dump(unified_meta, f, ensure_ascii=False, indent=2)
            print(f"   ✓ Updated {metadata_path} with TFDS shard metadata")
    else:
        print(f"\nStep 4: Skipping TFDS format generation (--skip-tfds-generation)")

    # Summary
    print(f"\n" + "=" * 80)
    print(f"✅ Done! Dataset ready at: {merged_dir}")
    print(f"=" * 80)
    print(f"📊 Summary:")
    print(f"   Episodes: {len(episodes)}")
    print(f"   Shards: {len(unified_meta.get('shards', []))}")
    print(f"   Train directory: {train_dir}")
    print(f"   Metadata: {metadata_path}")
    if tfds_export_info:
        print(f"   TFDS dataset dir: {tfds_export_info['tfds_dir']}")
    print()
    print(f"📖 Usage:")
    print(f"   # Method 1: Use builder_from_directory (recommended)")
    print(f"   import tensorflow_datasets as tfds")
    print(f"   builder = tfds.builder_from_directory(builder_dir='{merged_dir / dataset_name / '1.0.0'}')")
    print(f"   ds = builder.as_dataset(split='{split}')")
    print()
    print(f"   # Method 2: Use DeliveryOpenxBuilder directly")
    print(f"   from leju.tools.tfds_builder_delivery_openx import DeliveryOpenxBuilder")
    print(f"   builder = DeliveryOpenxBuilder(source_dir='{merged_dir}')")
    if not skip_tfds_generation:
        print(f"   builder.download_and_prepare()  # Already done, but will regenerate features.json")
    else:
        print(f"   builder.download_and_prepare()  # Run this to generate TFDS format")
    print(f"   ds = builder.as_dataset(split='{split}')")
    print()
    print(f"   # Note: features.json is intentionally not included in the output.")
    print(f"   # TFDS will regenerate it using _generate_examples() when loading, ensuring")
    print(f"   # episode_metadata is correctly extracted from step-level TFRecord data.")
    
    return merged_dir


def build_arg_parser() -> argparse.ArgumentParser:
    """Build command-line argument parser."""
    ap = argparse.ArgumentParser(
        description="Combine multiple episode directories into a single TFDS dataset.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Combine all episodes in output/ directory
  python combine_episodes_to_tfds.py --output_dir output/

  # Specify custom output directory
  python combine_episodes_to_tfds.py --output_dir output/ --merged_dir /path/to/merged

  # Skip TFDS format generation (only merge files)
  python combine_episodes_to_tfds.py --output_dir output/ --skip-tfds-generation
        """.strip(),
    )
    ap.add_argument(
        "--output_dir",
        type=Path,
        required=True,
        help="Directory containing episode subdirectories (each with rlds_metadata.json and TFRecord files)",
    )
    ap.add_argument(
        "--merged_dir",
        type=Path,
        default=None,
        help="Output directory for merged dataset (default: output_dir.parent / 'delivery_openx_merged')",
    )
    ap.add_argument(
        "--dataset_name",
        default="delivery_openx",
        help="Dataset name for file naming (default: delivery_openx)",
    )
    ap.add_argument(
        "--split",
        default="train",
        help="Split name (default: train)",
    )
    ap.add_argument(
        "--skip-tfds-generation",
        action="store_true",
        help="Skip download_and_prepare() call (only merge files and create metadata)",
    )
    return ap


def main(argv: Optional[List[str]] = None):
    """Main entry point."""
    ap = build_arg_parser()
    args = ap.parse_args(argv)
    
    if not args.output_dir.exists():
        raise FileNotFoundError(f"Output directory not found: {args.output_dir}")
    
    if not args.output_dir.is_dir():
        raise ValueError(f"Output directory is not a directory: {args.output_dir}")
    
    try:
        merged_dir = combine_episodes_to_tfds(
            output_dir=args.output_dir,
            merged_dir=args.merged_dir,
            dataset_name=args.dataset_name,
            split=args.split,
            skip_tfds_generation=args.skip_tfds_generation,
        )
        return 0
    except Exception as e:
        print(f"\n❌ Error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
