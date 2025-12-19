#!/usr/bin/env python3
"""
Verify world_vector and rotation_delta calculations in TFDS dataset.

Usage:
    python verify_deltas.py /path/to/dataset/delivery_openx/1.0.0

This script checks:
1. world_vector[t] ≈ tcp_pos[t+1] - tcp_pos[t]
2. rotation_delta has no discontinuities (wrap-around)
3. Plots curves for visual inspection
"""

import json
import sys
from pathlib import Path
import numpy as np

try:
    import tensorflow_datasets as tfds
    import tensorflow as tf
except ImportError:
    print("Please install tensorflow-datasets: pip install tensorflow-datasets")
    sys.exit(1)

try:
    import matplotlib.pyplot as plt
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False
    print("Warning: matplotlib not installed, skipping plots")


def load_episode(dataset_path: str, episode_idx: int = 0):
    """Load a single episode from the dataset."""
    # Add dataset path to TFDS data dir
    data_dir = str(Path(dataset_path).parent.parent)
    ds = tfds.load('delivery_openx', split='train', data_dir=data_dir)
    
    for i, episode in enumerate(ds):
        if i == episode_idx:
            return episode
    raise ValueError(f"Episode {episode_idx} not found")


def extract_arrays(episode):
    """Extract relevant arrays from episode."""
    tcp_pos_left = []
    tcp_quat_left = []
    world_vector = []
    rotation_delta = []
    
    for step in episode['steps']:
        tcp_pos_left.append(step['observation']['state']['tcp_pose_left'][:3].numpy())
        tcp_quat_left.append(step['observation']['state']['tcp_pose_left'][3:].numpy())
        world_vector.append(step['action']['world_vector'].numpy())
        rotation_delta.append(step['action']['rotation_delta'].numpy())
    
    return {
        'tcp_pos_left': np.array(tcp_pos_left),
        'tcp_quat_left': np.array(tcp_quat_left),
        'world_vector': np.array(world_vector),
        'rotation_delta': np.array(rotation_delta),
    }


def verify_world_vector(data):
    """Verify world_vector[t] = tcp_pos[t+1] - tcp_pos[t]."""
    tcp_pos = data['tcp_pos_left']
    world_vector = data['world_vector']
    
    n_steps = len(tcp_pos)
    errors = []
    
    print("\n" + "=" * 60)
    print("📐 Verifying world_vector = tcp_pos[t+1] - tcp_pos[t]")
    print("=" * 60)
    
    for t in range(n_steps - 1):
        expected = tcp_pos[t + 1] - tcp_pos[t]
        actual = world_vector[t]
        error = np.linalg.norm(expected - actual)
        errors.append(error)
        
        if error > 1e-5:
            print(f"  ⚠️  Step {t}: error = {error:.6f}")
            print(f"      Expected: {expected}")
            print(f"      Actual:   {actual}")
    
    # Check last step (should be zeros)
    if np.linalg.norm(world_vector[-1]) > 1e-5:
        print(f"  ⚠️  Last step world_vector should be zeros: {world_vector[-1]}")
    
    max_error = max(errors) if errors else 0
    mean_error = np.mean(errors) if errors else 0
    
    if max_error < 1e-5:
        print(f"  ✅ All {n_steps - 1} steps verified! Max error: {max_error:.2e}")
    else:
        print(f"  ❌ Verification failed! Max error: {max_error:.2e}, Mean: {mean_error:.2e}")
    
    return errors


def check_rotation_discontinuities(data, threshold=0.5):
    """Check for discontinuities in rotation_delta."""
    rotation_delta = data['rotation_delta']
    
    print("\n" + "=" * 60)
    print("🔄 Checking rotation_delta for discontinuities")
    print("=" * 60)
    
    discontinuities = []
    for t in range(1, len(rotation_delta)):
        diff = np.abs(rotation_delta[t] - rotation_delta[t - 1])
        if np.any(diff > threshold):
            discontinuities.append((t, diff))
            print(f"  ⚠️  Step {t}: jump = {diff} rad")
    
    if not discontinuities:
        print(f"  ✅ No discontinuities found (threshold: {threshold} rad)")
    else:
        print(f"  ❌ Found {len(discontinuities)} discontinuities")
    
    return discontinuities


def plot_curves(data, output_path: str = None):
    """Plot world_vector and rotation_delta curves."""
    if not HAS_MATPLOTLIB:
        return
    
    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    
    # World vector
    ax = axes[0, 0]
    wv = data['world_vector']
    ax.plot(wv[:, 0], label='x', alpha=0.8)
    ax.plot(wv[:, 1], label='y', alpha=0.8)
    ax.plot(wv[:, 2], label='z', alpha=0.8)
    ax.set_title('world_vector (left arm)')
    ax.set_xlabel('Step')
    ax.set_ylabel('Delta position (m)')
    ax.legend()
    ax.grid(True, alpha=0.3)
    
    # Rotation delta
    ax = axes[0, 1]
    rd = data['rotation_delta']
    ax.plot(rd[:, 0], label='roll', alpha=0.8)
    ax.plot(rd[:, 1], label='pitch', alpha=0.8)
    ax.plot(rd[:, 2], label='yaw', alpha=0.8)
    ax.set_title('rotation_delta (left arm)')
    ax.set_xlabel('Step')
    ax.set_ylabel('Delta rotation (rad)')
    ax.legend()
    ax.grid(True, alpha=0.3)
    
    # TCP position
    ax = axes[1, 0]
    tcp = data['tcp_pos_left']
    ax.plot(tcp[:, 0], label='x', alpha=0.8)
    ax.plot(tcp[:, 1], label='y', alpha=0.8)
    ax.plot(tcp[:, 2], label='z', alpha=0.8)
    ax.set_title('TCP position (left arm)')
    ax.set_xlabel('Step')
    ax.set_ylabel('Position (m)')
    ax.legend()
    ax.grid(True, alpha=0.3)
    
    # Verify: computed vs actual world_vector
    ax = axes[1, 1]
    computed_wv = np.diff(tcp, axis=0)
    actual_wv = wv[:-1]
    ax.plot(np.linalg.norm(computed_wv - actual_wv, axis=1), 'r-', alpha=0.8)
    ax.set_title('world_vector error: |computed - actual|')
    ax.set_xlabel('Step')
    ax.set_ylabel('Error (m)')
    ax.grid(True, alpha=0.3)
    
    plt.tight_layout()
    
    if output_path:
        plt.savefig(output_path, dpi=150)
        print(f"\n📊 Plot saved to: {output_path}")
    else:
        plt.show()


def main():
    if len(sys.argv) < 2:
        print("Usage: python verify_deltas.py /path/to/dataset/delivery_openx/1.0.0 [episode_idx]")
        sys.exit(1)
    
    dataset_path = sys.argv[1]
    episode_idx = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    
    print(f"\n📂 Dataset: {dataset_path}")
    print(f"📋 Episode: {episode_idx}")
    
    episode = load_episode(dataset_path, episode_idx)
    data = extract_arrays(episode)
    
    print(f"📊 Steps: {len(data['tcp_pos_left'])}")
    
    # Verify
    verify_world_vector(data)
    check_rotation_discontinuities(data)
    
    # Plot
    output_path = Path(dataset_path) / f"delta_verification_ep{episode_idx}.png"
    plot_curves(data, str(output_path))


if __name__ == "__main__":
    main()

