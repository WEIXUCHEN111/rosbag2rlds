# World Vector and Rotation Delta Computation

## Overview

This document describes how `world_vector` and `rotation_delta` are computed in the Open-X format dataset conversion. These fields represent the change in end-effector (TCP) position and orientation between consecutive time steps, which are essential for training Open-X models like RT-1 and RT-1-X.

## Prerequisites

- **TCP Pose**: The Tool Center Point (TCP) position and orientation are computed using Forward Kinematics (FK) via the Drake library
- **Coordinate Frame**: All poses are relative to the robot's `base_link` frame
- **Dual-Arm Support**: The system supports both left and right arms, with separate calculations for each

---

## World Vector Computation

### Definition

`world_vector` represents the **3D position change** (relative displacement) of the TCP between consecutive time steps.

### Formula

```
world_vector = TCP_position_current - TCP_position_previous
```

### Implementation Details

1. **TCP Position Source**:
   - Computed using Forward Kinematics (FK) from joint positions
   - Left arm: `tcp_position_left` (3D vector `[x, y, z]` in meters)
   - Right arm: `tcp_position_right` (3D vector `[x, y, z]` in meters)

2. **Calculation**:
   ```python
   # For each arm
   if prev_tcp_pos is not None:
       world_vector = tcp_pos_current - prev_tcp_pos
   else:
       world_vector = [0.0, 0.0, 0.0]  # First step: no previous position
   ```

3. **Output Fields**:
   - `action/world_vector`: Main field (uses left arm value for compatibility)
   - `action/world_vector_left`: Left arm specific
   - `action/world_vector_right`: Right arm specific

### Properties

- **Units**: Meters
- **Format**: `[x, y, z]` - 3D displacement vector
- **Coordinate Frame**: Relative to `base_link`
- **Range**: Typically `[-2.0, 2.0]` meters for RT-1-X models
- **First Step**: Zero vector `[0.0, 0.0, 0.0]` (no previous position)

### Example

```
Step 0: TCP_position = [0.452, 0.092, 0.148]
        world_vector = [0.0, 0.0, 0.0]  (first step)

Step 1: TCP_position = [0.452, 0.092, 0.148]
        world_vector = [0.0, 0.0, 0.0]  (no change)

Step 2: TCP_position = [0.452, 0.091, 0.148]
        world_vector = [-0.00001, -0.00008, 0.00034]  (small movement)
```

---

## Rotation Delta Computation

### Definition

`rotation_delta` represents the **3D rotation change** (relative rotation) of the TCP orientation between consecutive time steps, expressed as Euler angles.

### Formula

```
rotation_delta = Euler(q_current * q_previous.inverse())
```

Where:
- `q_current`: Current TCP orientation as quaternion `[x, y, z, w]`
- `q_previous`: Previous TCP orientation as quaternion `[x, y, z, w]`
- `q_previous.inverse()`: Inverse quaternion (represents the inverse rotation)
- `*`: Quaternion multiplication (composition of rotations)
- `Euler(...)`: Conversion from quaternion to Euler angles `[roll, pitch, yaw]`

### Implementation Details

1. **TCP Orientation Source**:
   - Computed using Forward Kinematics (FK) from joint positions
   - Left arm: `tcp_orientation_left` (quaternion `[x, y, z, w]`)
   - Right arm: `tcp_orientation_right` (quaternion `[x, y, z, w]`)

2. **Calculation Steps**:
   ```python
   # Step 1: Convert quaternions to scipy Rotation objects
   rot_current = Rotation.from_quat(quat_current)    # [x, y, z, w]
   rot_previous = Rotation.from_quat(quat_previous)   # [x, y, z, w]
   
   # Step 2: Compute relative rotation
   # q_delta = q_current * q_previous.inverse()
   rot_delta = rot_current * rot_previous.inv()
   
   # Step 3: Convert to Euler angles [roll, pitch, yaw]
   rotation_delta = rot_delta.as_euler('xyz')
   ```

3. **Output Fields**:
   - `action/rotation_delta`: Main field (uses left arm value for compatibility)
   - `action/rotation_delta_left`: Left arm specific
   - `action/rotation_delta_right`: Right arm specific

### Properties

- **Units**: Radians
- **Format**: `[roll, pitch, yaw]` - Euler angles in XYZ order
- **Coordinate Frame**: Relative to `base_link`
- **Range**: Typically `[-π/2, π/2]` radians for RT-1-X models
- **First Step**: Zero vector `[0.0, 0.0, 0.0]` (no previous orientation)

### Quaternion to Euler Conversion

The quaternion `[x, y, z, w]` is converted to Euler angles using the XYZ convention:
- **Roll**: Rotation around X-axis
- **Pitch**: Rotation around Y-axis
- **Yaw**: Rotation around Z-axis

### Example

```
Step 0: TCP_quaternion = [-0.161, -0.769, 0.025, 0.618]
         rotation_delta = [0.0, 0.0, 0.0]  (first step)

Step 1: TCP_quaternion = [-0.161, -0.769, 0.025, 0.618]
         rotation_delta = [0.0, 0.0, 0.0]  (no change)

Step 2: TCP_quaternion = [-0.161, -0.770, 0.026, 0.617]
         rotation_delta = [-0.00054, -0.00064, 0.00008]  (small rotation)
```

---

## Dual-Arm Support

### Left and Right Arms

The system computes separate values for both arms:

- **Left Arm**:
  - `tcp_position_left` → `world_vector_left`
  - `tcp_orientation_left` → `rotation_delta_left`

- **Right Arm**:
  - `tcp_position_right` → `world_vector_right`
  - `tcp_orientation_right` → `rotation_delta_right`

### Compatibility Mode

For compatibility with single-arm models (e.g., RT-1, RT-1-X), the main fields use the **left arm** values:

- `action/world_vector` = `action/world_vector_left`
- `action/rotation_delta` = `action/rotation_delta_left`

This ensures backward compatibility while providing detailed dual-arm information in the optional fields.

---

## Data Flow

```
Joint Positions (28-dim array)
    ↓
Forward Kinematics (Drake)
    ↓
TCP Position [x, y, z]          TCP Orientation [x, y, z, w]
    ↓                                    ↓
Previous TCP Position            Previous TCP Orientation
    ↓                                    ↓
world_vector = current - previous    rotation_delta = Euler(q_current * q_previous.inv())
    ↓                                    ↓
action/world_vector              action/rotation_delta
action/world_vector_left         action/rotation_delta_left
action/world_vector_right        action/rotation_delta_right
```

---

## Technical Notes

### Forward Kinematics

- **Library**: Drake (version 1.26.0+)
- **URDF**: Robot model loaded from `biped_s49.urdf`
- **TCP Links**:
  - Left arm: `zarm_l7_end_effector`
  - Right arm: `zarm_r7_end_effector`
- **Base Frame**: `base_link`

### Quaternion Format

- **Storage**: ROS standard `[x, y, z, w]`
- **Normalization**: Quaternions are automatically normalized by Drake
- **Identity**: `[0.0, 0.0, 0.0, 1.0]` represents no rotation

### Edge Cases

1. **First Step**: Both `world_vector` and `rotation_delta` are zero vectors (no previous state)
2. **No Change**: If TCP pose is identical between steps, both deltas are zero
3. **FK Failure**: If FK calculation fails, TCP pose defaults to zero/identity, resulting in zero deltas

---

## Usage in Open-X Models

### RT-1 / RT-1-X Training

These fields are used by Open-X models for:
- **Training**: Learning end-effector motion policies
- **Inference**: Generating robot actions from observations
- **Format Compatibility**: Standard Open-X action space

### Expected Ranges

- **world_vector**: `[-2.0, 2.0]` meters (typical for RT-1-X)
- **rotation_delta**: `[-π/2, π/2]` radians (typical for RT-1-X)

---

## References

- **Open-X Embodiment**: https://github.com/google-deepmind/open_x_embodiment
- **Drake Documentation**: https://drake.mit.edu/
- **Quaternion Math**: https://en.wikipedia.org/wiki/Quaternion
- **Euler Angles**: https://en.wikipedia.org/wiki/Euler_angles

