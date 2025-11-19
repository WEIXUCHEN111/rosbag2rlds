# Observation / Action Field Reference

This table mirrors the content of `builder.info.doc` and summarizes the Open-X delivery dataset schema.

**Status**: All fields listed below are included in the final production version.

## Observation

| Path | Description | Shape/Type | Source | Notes |
| --- | --- | --- | --- | --- |
| **Image Fields** |
| observation/image_primary/image | Head camera frame (decoded numpy array). | `(H, W, 3)` uint8 for RGB, `(H, W, 1)` uint16 for depth (auto-detected) | `/cam_h/color/image_raw/compressed` | Primary camera view (dtype/shape follow stream type) |
| observation/image_primary/bit_depth | Declared bit depth of encoded frame. | `()` int32 | PNG IHDR or JPEG metadata | 8 for RGB JPEG, 16 for depth PNG |
| observation/image_primary/format | Original encoding format (jpeg/png/etc). | Text | ROS message | Metadata |
| observation/image_primary/camera | Logical camera label (head/left/right). | Text | Metadata | Metadata |
| observation/image_primary/topic | ROS topic name. | Text | Metadata | Metadata |
| observation/image_primary/stream_type | Modality (rgb/depth). | Text | Metadata | Metadata |
| observation/image_aux_k/image | Additional RGB/Depth cameras (k=1…N). | `(H, W, 3)` uint8 for RGB, `(H, W, 1)` uint16 for depth | `/cam_{l,r}/color/*`, `/cam_{h,l,r}/depth/*` | Auxiliary views (dtype/shape follow stream type) |
| observation/image_aux_k/bit_depth | Declared bit depth of encoded frame. | `()` int32 | PNG IHDR or JPEG metadata | Mirrors encoder output: 8 or 16 |
| observation/image_aux_k/format | Original encoding format. | Text | ROS message | Metadata |
| observation/image_aux_k/camera | Logical camera label. | Text | Metadata | Metadata |
| observation/image_aux_k/topic | ROS topic name. | Text | Metadata | Metadata |
| observation/image_aux_k/stream_type | Modality (rgb/depth). | Text | Metadata | Metadata |
| **State Fields** |
| observation/state/joint_position | Joint positions in radians. | `(28,)` float32 | `/sensors_data_raw.joint_data.joint_q` | 28-DoF joint angles |
| observation/state/joint_velocity | Joint velocities in rad/s. | `(28,)` float32 | `/sensors_data_raw.joint_data.joint_v` | 28-DoF joint velocities |
| observation/state/joint_torque | Joint torques in N·m. | `(28,)` float32 | `/sensors_data_raw.joint_data.joint_torque` | Measured torques |
| observation/state/eef_position | End-effector pose state (hand joint angles). | `(12,)` float32 | `/dexhand/state` or `/leju_claw_state` | dexhand: 12 dims (finger joints), claw: padded to 12 |
| observation/state/eef_velocity | End-effector velocity. | `(12,)` float32 | `/dexhand/state` or `/leju_claw_state` | rad/s for joint velocities |
| observation/state/eef_effort | End-effector effort/torque. | `(12,)` float32 | `/dexhand/state` or `/leju_claw_state` | N·m for torques |
| observation/state/tcp_position_left | Left arm TCP position [x, y, z] in meters. | `(3,)` float32 | Forward Kinematics (Drake) | Relative to base_link |
| observation/state/tcp_position_right | Right arm TCP position [x, y, z] in meters. | `(3,)` float32 | Forward Kinematics (Drake) | Relative to base_link |
| observation/state/tcp_orientation_left | Left arm TCP orientation as quaternion [x, y, z, w]. | `(4,)` float32 | Forward Kinematics (Drake) | Relative to base_link |
| observation/state/tcp_orientation_right | Right arm TCP orientation as quaternion [x, y, z, w]. | `(4,)` float32 | Forward Kinematics (Drake) | Relative to base_link |
| **Other Fields** |
| observation/timestamp | Nanosecond timestamp aligned to primary camera. | `()` int64 | ROS header stamp | Timeline synchronization |
| observation/natural_language_instruction | Episode-level task instruction (constant per episode). | Text | `episode_metadata/global_language_instruction` | Open-X format, from sidecar JSON |
| observation/subtask_language_instruction | Step-level sub-task instruction (dynamic per step). | Text | sidecar `marks` (skillDetail/enSkillDetail) | Changes based on active mark |

## Action

| Path | Description | Shape/Type | Source | Notes |
| --- | --- | --- | --- | --- |
| **Agent Fields (Original Joint/EEF Commands)** |
| action/agent/joint_position | Commanded joint positions in radians. | `(28,)` float32 | `/joint_cmd.joint_q` | Same order as observation |
| action/agent/joint_velocity | Commanded joint velocities in rad/s. | `(28,)` float32 | `/joint_cmd.joint_v` | Same order as observation |
| action/agent/joint_torque | Commanded joint torques/feedforward in N·m. | `(28,)` float32 | `/joint_cmd.tau` | Feedforward commands |
| action/agent/eef_position | End-effector position command. | `(12,)` float32 | `/control_robot_hand_position` or `/leju_claw_command` | dexhand/claw commands |
| action/agent/eef_velocity | End-effector velocity command. | `(12,)` float32 | `/control_robot_hand_position` or `/leju_claw_command` | Zeros for dexhand |
| **Open-X Format Fields (for RT-1/RT-1-X training)** |
| action/world_vector | TCP 3D position change (relative displacement) in meters. | `(3,)` float32 | Computed from TCP position delta (FK) | Main field: uses left arm value. Format: [x, y, z] relative to base_link |
| action/rotation_delta | TCP 3D rotation change (relative rotation) in radians. | `(3,)` float32 | Computed from TCP orientation delta (FK) | Main field: uses left arm value. Format: [roll, pitch, yaw] relative to base_link |
| action/world_vector_left | Left arm TCP position change in meters. | `(3,)` float32 | Computed from left arm TCP position delta | Optional field: detailed left arm info |
| action/world_vector_right | Right arm TCP position change in meters. | `(3,)` float32 | Computed from right arm TCP position delta | Optional field: detailed right arm info |
| action/rotation_delta_left | Left arm TCP rotation change in radians. | `(3,)` float32 | Computed from left arm TCP orientation delta | Optional field: detailed left arm info |
| action/rotation_delta_right | Right arm TCP rotation change in radians. | `(3,)` float32 | Computed from right arm TCP orientation delta | Optional field: detailed right arm info |
| action/gripper_closedness_action | Gripper action (placeholder for dexterous hands). | `(1,)` float32 | Placeholder value 0.0 | Not meaningful for dexterous hands (use eef_position instead) |
| action/terminate_episode | Episode termination flag. | `()` float32 | Set from `is_last` | 1.0: terminate, 0.0: continue |

## Episode Metadata

| Key | Description | Type | Notes |
| --- | --- | --- | --- |
| episode_id | Unique identifier derived from bag filename. | Text | Episode identifier |
| bag_path | Absolute path to the ROS bag. | Text | Source bag location |
| eef_type | Detected end-effector type. | Text | "dexhand" or "leju_claw" |
| eef_dim | Dimension of EEF vectors. | int32 | 2 or 12 |
| timeline | Timeline reference for alignment. | Text | Currently "camera" |
| num_steps | Number of aligned steps in episode. | int32 | Episode length |
| global_language_instruction | Episode-level task instruction. | Text | From sidecar JSON (taskGroupCode/taskGroupName) |
| camera_info_json | Raw `sensor_msgs/CameraInfo` dump per camera. | Text | JSON string |
| camera_intrinsics_json | Simplified intrinsics per camera (K, D, P matrices). | Text | JSON string |
| camera_extrinsics_json | URDF-derived extrinsics per camera (transform matrices). | Text | JSON string |
| sidecar_json | Original sidecar payload (prompts, marks, metadata). | Text | JSON string |
| joint_names_json | Ordered joint names from URDF (if available). | Text | JSON array of strings |

## Field Summary
### Observation Fields (Total: 19+)
- **Image fields**: `image_primary` + `image_aux_k` (k=1,2,3...) with metadata (format, camera, topic, stream_type)
- **Image metadata**: `bit_depth` now records each frame's true encoder bit depth (8-bit RGB vs 16-bit depth)
- **State fields**: 
  - Joint state: `joint_position`, `joint_velocity`, `joint_torque`
  - Hand state: `eef_position`, `eef_velocity`, `eef_effort` (hand joint angles)
  - TCP pose: `tcp_position_left`, `tcp_position_right`, `tcp_orientation_left`, `tcp_orientation_right` (computed via FK)
- **Other fields**: `timestamp`, `natural_language_instruction`, `subtask_language_instruction`

### Action Fields (Total: 13)
- **Agent fields** (original): `agent/joint_position`, `agent/joint_velocity`, `agent/joint_torque`, `agent/eef_position`, `agent/eef_velocity`
- **Open-X format fields** (main): `world_vector`, `rotation_delta`, `gripper_closedness_action`, `terminate_episode`
- **Open-X format fields** (optional, dual-arm): `world_vector_left`, `world_vector_right`, `rotation_delta_left`, `rotation_delta_right`

### Episode Metadata Fields (Total: 12)
- Episode identification, EEF info, camera parameters, language instructions, joint names

**All fields listed above are included in the final production version.**
