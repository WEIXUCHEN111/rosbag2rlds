#!/usr/bin/env python3
"""
Diagnostic tool to analyze TF data quality in ROS bag files.
Helps identify dropped frames and timing issues.

Usage:
    python diagnose_tf.py /path/to/file.bag
    python diagnose_tf.py /path/to/file.bag --frame zarm_l7_end_effector
"""

import argparse
import sys
from pathlib import Path
import numpy as np

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from tools.tf_reader import read_tf_from_bag
import writer as legacy_writer

try:
    rosbag = legacy_writer.rosbag
except AttributeError as exc:
    raise ImportError("writer.py must expose rosbag import") from exc


def analyze_tf_timing(timestamps_ns, frame_name):
    """Analyze timing statistics for a TF frame."""
    if len(timestamps_ns) == 0:
        print(f"  ❌ No data for frame '{frame_name}'")
        return
    
    timestamps_s = timestamps_ns / 1e9
    diffs = np.diff(timestamps_s)
    
    print(f"\n📊 Frame: {frame_name}")
    print(f"  Total samples: {len(timestamps_ns)}")
    print(f"  Duration: {timestamps_s[-1] - timestamps_s[0]:.2f}s")
    print(f"  Average frequency: {len(timestamps_ns) / (timestamps_s[-1] - timestamps_s[0]):.2f} Hz")
    print(f"\n  Time intervals (seconds):")
    print(f"    Min:    {np.min(diffs):.4f}s ({1/np.min(diffs):.1f} Hz)")
    print(f"    Max:    {np.max(diffs):.4f}s ({1/np.max(diffs):.1f} Hz)")
    print(f"    Mean:   {np.mean(diffs):.4f}s ({1/np.mean(diffs):.1f} Hz)")
    print(f"    Median: {np.median(diffs):.4f}s ({1/np.median(diffs):.1f} Hz)")
    print(f"    Std:    {np.std(diffs):.4f}s")
    
    # Detect large gaps (potential dropped frames)
    threshold_s = 0.2  # 200ms
    large_gaps = diffs > threshold_s
    if np.any(large_gaps):
        gap_indices = np.where(large_gaps)[0]
        print(f"\n  ⚠️  Detected {len(gap_indices)} large gaps (>{threshold_s*1000:.0f}ms):")
        for i in gap_indices[:10]:  # Show first 10
            print(f"    Gap at index {i}: {diffs[i]*1000:.1f}ms (between {timestamps_s[i]:.2f}s and {timestamps_s[i+1]:.2f}s)")
        if len(gap_indices) > 10:
            print(f"    ... and {len(gap_indices) - 10} more gaps")
    else:
        print(f"\n  ✅ No large gaps detected (all intervals <{threshold_s*1000:.0f}ms)")


def main():
    parser = argparse.ArgumentParser(description="Diagnose TF data quality in ROS bag")
    parser.add_argument("bag", help="Path to ROS bag file")
    parser.add_argument("--tf_topic", default="/tf", help="TF topic name (default: /tf)")
    parser.add_argument("--frame", help="Specific frame to analyze (optional)")
    parser.add_argument("--base_frame", default="base_link", help="Base frame for transform lookup")
    args = parser.parse_args()
    
    bag_path = Path(args.bag)
    if not bag_path.exists():
        print(f"❌ Bag file not found: {bag_path}")
        return 1
    
    print(f"🔍 Analyzing TF data in: {bag_path}")
    print(f"   TF topic: {args.tf_topic}")
    
    # Read TF data
    with rosbag.Bag(str(bag_path), 'r') as bag:
        tf_buffer, tf_timestamps = read_tf_from_bag(bag, tf_topic=args.tf_topic)
    
    if len(tf_timestamps) == 0:
        print(f"\n❌ No TF data found in topic '{args.tf_topic}'")
        return 1
    
    print(f"\n✅ Found {len(tf_timestamps)} TF messages")
    print(f"   Unique frames: {len(tf_buffer.transforms)}")
    
    # List all frames
    all_frames = sorted(tf_buffer.transforms.keys())
    print(f"\n📋 All frames ({len(all_frames)}):")
    for frame in all_frames:
        count = len(tf_buffer.transforms[frame])
        print(f"  - {frame}: {count} samples")
    
    # Analyze specific frame or common TCP frames
    frames_to_analyze = []
    if args.frame:
        frames_to_analyze = [args.frame]
    else:
        # Auto-detect common TCP frames
        tcp_candidates = [
            "zarm_l7_end_effector", "zarm_r7_end_effector",
            "zarm_l7_link", "zarm_r7_link",
            "left_end_effector", "right_end_effector",
        ]
        frames_to_analyze = [f for f in tcp_candidates if f in all_frames]
    
    if not frames_to_analyze:
        print(f"\n⚠️  No TCP frames found. Use --frame to specify a frame to analyze.")
        return 0
    
    # Analyze each frame
    for frame in frames_to_analyze:
        if frame not in tf_buffer.transforms:
            print(f"\n❌ Frame '{frame}' not found in TF data")
            continue
        
        frame_data = tf_buffer.transforms[frame]
        timestamps = np.array(sorted(frame_data.keys()), dtype=np.int64)
        analyze_tf_timing(timestamps, frame)
    
    print(f"\n✅ Analysis complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())

