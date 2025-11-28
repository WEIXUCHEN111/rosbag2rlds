"""TF (Transform) reading utilities for extracting TCP poses from rosbag."""

from __future__ import annotations

from typing import Dict, Optional, Tuple
import numpy as np
import os


class TFBuffer:
    """Buffer for storing and querying TF transforms from rosbag."""
    
    def __init__(self):
        """Initialize empty TF buffer."""
        self.transforms: Dict[str, Dict[int, TransformStamped]] = {}
        # Structure: {frame_id: {timestamp_ns: TransformStamped}}
        self.all_timestamps: list[int] = []
    
    def add_transform(self, transform: TransformStamped, timestamp_ns: int):
        """
        Add a transform to the buffer.
        
        Args:
            transform: TransformStamped message
            timestamp_ns: Timestamp in nanoseconds
        """
        child_frame = transform.child_frame_id
        if child_frame not in self.transforms:
            self.transforms[child_frame] = {}
        
        self.transforms[child_frame][timestamp_ns] = transform
        self.all_timestamps.append(timestamp_ns)
    
    def get_transform(
        self,
        target_frame: str,
        source_frame: str,
        timestamp_ns: int,
        tolerance_ns: int = 200000000,  # 100ms tolerance
        visited: Optional[set] = None,  # Track visited frames to prevent cycles
    ) -> Optional[Tuple[np.ndarray, np.ndarray]]:
        """
        Get transform from source_frame to target_frame at given timestamp.
        Supports transform chain traversal.
        
        Args:
            target_frame: Target frame (e.g., "base_link")
            source_frame: Source frame (e.g., "zarm_l7_link")
            timestamp_ns: Timestamp in nanoseconds
            tolerance_ns: Maximum time difference for lookup (default: 100ms)
            visited: Set of visited frames (for cycle detection)
        
        Returns:
            Tuple of (position, quaternion) or None if not found
            - position: [x, y, z] in meters
            - quaternion: [x, y, z, w] (ROS format)
        """
        # Initialize visited set on first call
        if visited is None:
            visited = set()
        
        # If source and target are the same, return identity
        if source_frame == target_frame:
            return np.array([0.0, 0.0, 0.0], dtype=np.float32), np.array([0.0, 0.0, 0.0, 1.0], dtype=np.float32)
        
        # Prevent cycles
        if source_frame in visited:
            return None
        visited.add(source_frame)
        
        # Try direct lookup first
        if source_frame in self.transforms:
            frame_transforms = self.transforms[source_frame]
            
            # Find closest timestamp
            closest_ts = None
            min_diff = float('inf')
            
            for ts in frame_transforms.keys():
                diff = abs(ts - timestamp_ns)
                if diff < min_diff and diff <= tolerance_ns:
                    min_diff = diff
                    closest_ts = ts
            
            if closest_ts is not None:
                transform = frame_transforms[closest_ts]
                parent_frame = transform.header.frame_id
                
                # Check if parent frame matches target_frame (direct connection)
                if parent_frame == target_frame:
                    return self._extract_pose(transform)
                
                # If not direct, try to build transform chain
                # Recursively get transform from parent to target
                parent_pose = self.get_transform(target_frame, parent_frame, timestamp_ns, tolerance_ns, visited.copy())
                if parent_pose is not None:
                    # Compose transforms: target -> parent -> source
                    parent_pos, parent_quat = parent_pose
                    source_pos, source_quat = self._extract_pose(transform)
                    
                    # Compose quaternions and positions
                    from scipy.spatial.transform import Rotation
                    parent_rot = Rotation.from_quat(parent_quat)  # [x, y, z, w]
                    source_rot = Rotation.from_quat(source_quat)
                    composed_rot = source_rot * parent_rot
                    composed_quat = composed_rot.as_quat()  # [x, y, z, w]
                    
                    # Compose positions: parent_pos + parent_rot * source_pos
                    source_pos_rotated = parent_rot.apply(source_pos)
                    composed_pos = parent_pos + source_pos_rotated
                    
                    return composed_pos.astype(np.float32), composed_quat.astype(np.float32)
        
        return None
    
    def _extract_pose(self, transform: TransformStamped) -> Tuple[np.ndarray, np.ndarray]:
        """
        Extract position and quaternion from TransformStamped.
        
        Args:
            transform: TransformStamped message
        
        Returns:
            Tuple of (position, quaternion)
            - position: [x, y, z] in meters
            - quaternion: [x, y, z, w] (ROS format)
        """
        t = transform.transform.translation
        r = transform.transform.rotation
        
        position = np.array([t.x, t.y, t.z], dtype=np.float32)
        quaternion = np.array([r.x, r.y, r.z, r.w], dtype=np.float32)
        
        return position, quaternion
    
    def has_frame(self, frame_id: str) -> bool:
        """Check if frame exists in buffer."""
        return frame_id in self.transforms
    
    def get_timestamps(self) -> np.ndarray:
        """Get all timestamps in buffer."""
        if not self.all_timestamps:
            return np.array([], dtype=np.int64)
        return np.unique(np.array(self.all_timestamps, dtype=np.int64))


def read_tf_from_bag(
    bag: "rosbag.Bag",
    tf_topic: str = "/tf",
) -> Tuple[TFBuffer, np.ndarray]:
    """
    Read TF transforms from rosbag.
    
    Args:
        bag: Open rosbag.Bag instance
        tf_topic: TF topic name (default: "/tf")
    
    Returns:
        Tuple of (TFBuffer, timestamps_array)
        - TFBuffer: Buffer containing all transforms
        - timestamps: Array of timestamps in nanoseconds
    """
    tf_buffer = TFBuffer()
    timestamps = []
    
    # Check if TF topic exists
    try:
        topic_info = bag.get_type_and_topic_info()[1]
        if tf_topic not in topic_info:
            print(f"Info: TF topic '{tf_topic}' not found in bag. Will use FK calculation.")
            return tf_buffer, np.array([], dtype=np.int64)
    except Exception:
        pass
    
    try:
        transform_count = 0
        for topic, msg, t in bag.read_messages(topics=[tf_topic]):
            if hasattr(msg, 'transforms'):
                # TFMessage contains list of TransformStamped
                for transform in msg.transforms:
                    # Use message timestamp (transform.header.stamp) instead of bag write time (t)
                    # This ensures proper alignment with other sensor data that also uses message timestamps
                    timestamp_ns = int(transform.header.stamp.to_nsec())
                    tf_buffer.add_transform(transform, timestamp_ns)
                    timestamps.append(timestamp_ns)
                    transform_count += 1

        if transform_count > 0:
            print(f"✓ Read {transform_count} TF transforms from '{tf_topic}'")
        else:
            print(f"Info: No TF transforms found in '{tf_topic}'. Will use FK calculation.")
    except Exception as e:
        print(f"Warning: Failed to read TF from bag: {e}. Will use FK calculation.")
    
    return tf_buffer, np.array(timestamps, dtype=np.int64) if timestamps else np.array([], dtype=np.int64)


def get_tcp_pose_from_tf(
    tf_buffer: TFBuffer,
    base_frame: str,
    tcp_frame: str,
    timestamp_ns: int,
    tolerance_ns: int = 100000000,  # 100ms
) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """
    Get TCP pose from TF buffer.
    
    Args:
        tf_buffer: TFBuffer instance
        base_frame: Base frame name (e.g., "base_link")
        tcp_frame: TCP frame name (e.g., "zarm_l7_end_effector")
        timestamp_ns: Timestamp in nanoseconds
        tolerance_ns: Maximum time difference for lookup
    
    Returns:
        Tuple of (position, quaternion) or None if not found
        - position: [x, y, z] in meters
        - quaternion: [x, y, z, w] (ROS format)
    """
    if not tf_buffer.has_frame(tcp_frame):
        return None
    
    return tf_buffer.get_transform(base_frame, tcp_frame, timestamp_ns, tolerance_ns)


def get_camera_extrinsics_from_tf(
    tf_buffer: TFBuffer,
    base_frame: str,
    camera_frame: str,
    timestamp_ns: int,
    tolerance_ns: int = 100000000,  # 100ms
) -> Optional[Dict]:
    """
    Get camera extrinsics (pose relative to base_frame) from TF buffer.
    
    Args:
        tf_buffer: TFBuffer instance
        base_frame: Base frame name (e.g., "base_link")
        camera_frame: Camera frame name (e.g., "camera_head_optical_link")
        timestamp_ns: Timestamp in nanoseconds
        tolerance_ns: Maximum time difference for lookup
    
    Returns:
        Dictionary with extrinsics information, or None if not found
        {
            "parent_link": base_frame,
            "child_link": camera_frame,
            "xyz": [x, y, z],
            "rpy": [roll, pitch, yaw],
            "transform_matrix": 4x4 matrix (list of lists)
        }
    """
    if not tf_buffer.has_frame(camera_frame):
        return None
    
    transform = tf_buffer.get_transform(base_frame, camera_frame, timestamp_ns, tolerance_ns)
    if transform is None:
        return None
    
    pos, quat = transform
    
    # Convert quaternion to rotation matrix
    from scipy.spatial.transform import Rotation
    rot = Rotation.from_quat(quat)  # [x, y, z, w]
    rpy = rot.as_euler('xyz')  # [roll, pitch, yaw]
    
    # Build 4x4 transform matrix
    rot_matrix = rot.as_matrix()
    # Convert all numpy types to Python native types for JSON serialization
    transform_matrix = [
        [float(rot_matrix[0, 0]), float(rot_matrix[0, 1]), float(rot_matrix[0, 2]), float(pos[0])],
        [float(rot_matrix[1, 0]), float(rot_matrix[1, 1]), float(rot_matrix[1, 2]), float(pos[1])],
        [float(rot_matrix[2, 0]), float(rot_matrix[2, 1]), float(rot_matrix[2, 2]), float(pos[2])],
        [0.0, 0.0, 0.0, 1.0],
    ]
    
    return {
        "parent_link": base_frame,
        "child_link": camera_frame,
        "xyz": [float(pos[0]), float(pos[1]), float(pos[2])],
        "rpy": [float(rpy[0]), float(rpy[1]), float(rpy[2])],
        "transform_matrix": transform_matrix,
    }


def find_urdf_in_mount_path(urdf_name: str = "biped_s49.urdf", mount_path: str = "/cos/files") -> Optional[str]:
    """
    Find URDF file in mount path.
    
    Args:
        urdf_name: URDF filename (default: "biped_s49.urdf")
        mount_path: Mount path to search (default: "/cos/files")
    
    Returns:
        Full path to URDF file, or None if not found
    """
    # Try direct path first
    direct_path = os.path.join(mount_path, urdf_name)
    if os.path.exists(direct_path):
        return direct_path
    
    # Try common subdirectories
    search_paths = [
        os.path.join(mount_path, "urdf", urdf_name),
        os.path.join(mount_path, "urdf", "biped_s49", "urdf", urdf_name),
        os.path.join(mount_path, "rosbag", "biped_s49", "urdf", urdf_name),
    ]
    
    for path in search_paths:
        if os.path.exists(path):
            return path
    
    return None


