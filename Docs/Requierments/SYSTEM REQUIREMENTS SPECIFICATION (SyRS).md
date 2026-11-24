
## Portable Robotic Manipulation and Mobile Robotics Platform

**Document:** MVP System Requirements Specification  
**Version:** 1.0 – Initial Architecture Baseline  
**Status:** Draft for Engineering Review  
**Scope:** MVP Development  
**System Architecture:** Distributed Embedded Control with ROS 2

---

# 1. Executive Summary

The project aims to develop a portable robotic manipulation system integrated with a mobile robotic platform.

The system consists of a human-operated leader arm, a servo-driven follower arm, and a six-wheel mobile rover. The system uses a Raspberry Pi as its main computing platform and dedicated ESP32 microcontrollers for real-time hardware interaction.

The system shall support three primary operational capabilities:

1. **Real-Time Mirroring:** The follower arm reproduces the movements of the human-operated leader arm.
    
2. **Teach & Repeat:** The system records movements from the leader arm and reproduces the recorded sequence on demand.
    
3. **Vision-Guided Manipulation:** The rover identifies an object using its webcam, determines the required picking position, and coordinates the follower arm to perform a picking operation.
    

The follower arm shall be portable and capable of being mounted on either the rover or a stationary desk setup.

The system architecture shall support future expansion into more advanced autonomous manipulation and AI-assisted robotics without requiring a complete redesign of the existing control architecture.

## 1.1 MVP Scope

The MVP includes:

- Six-joint passive leader arm.
    
- Six-joint servo-driven follower arm.
    
- Six-wheel mobile rover.
    
- Six motor encoders.
    
- Six-axis IMU (accelerometer and gyroscope).
    
- Raspberry Pi 4B.
    
- Three ESP32 microcontrollers.
    
- PCA9685 servo driver.
    
- TCA9548A I²C multiplexer.
    
- Rover-mounted USB webcam.
    
- ROS 2-based high-level communication architecture.
    
- Required power distribution and safety mechanisms.
    

## 1.2 Excluded from MVP

The following are explicitly outside the current MVP scope:

- NVIDIA Jetson Xavier Developer Kit.
    
- Kinect and Orbbec RGB-D cameras.
    
- Desk-side depth perception.
    
- Advanced AI-based manipulation.
    
- Chess, XO, drawing, and other application-specific demonstrations.
    
- Advanced autonomous navigation and obstacle avoidance.
    
- Arbitrary-angle and complex trajectory following as a completed feature.
    

The architecture should allow these capabilities to be introduced in later development phases.

---

# 2. System Architecture Overview

## 2.1 Main Subsystems

The system is divided into the following subsystems:

| ID     | Subsystem            | Main Responsibility                                 |
| ------ | -------------------- | --------------------------------------------------- |
| SYS-01 | Leader Arm           | Capture human arm movements                         |
| SYS-02 | Follower Arm         | Execute joint movements                             |
| SYS-03 | Rover                | Provide mobile movement and positioning             |
| SYS-04 | Main Computing Unit  | High-level coordination and ROS 2                   |
| SYS-05 | Vision System        | Detect and localize objects                         |
| SYS-06 | Communication System | Exchange commands and feedback                      |
| SYS-07 | Power System         | Supply regulated power to all components            |
| SYS-08 | System Integration   | Coordinate operational modes and subsystem behavior |

## 2.2 Hardware Allocation

### Leader Arm

- 6 × AS5600 magnetic encoders.
    
- 1 × TCA9548A I²C multiplexer.
    
- 1 × ESP32 dedicated to leader-side acquisition.
    

### Follower Arm

- 6 × MG996R positional servos.
    
- 6 × 25T metal servo horns.
    
- 1 × PCA9685 PWM servo driver.
    
- 1 × ESP32 dedicated to follower-side execution.
    
- Dedicated regulated servo power supply.
    

### Rover

- 6 × JGB37-520 geared DC motors with quadrature Hall encoders.
    
- Up to 3 × H-bridge motor drivers (final topology TBD).
    
- 1 × six-axis IMU.
    
- 1 × ESP32 dedicated to low-level rover control.
    
- 1 × Raspberry Pi 4B.
    
- 1 × USB webcam.
    

### Main Power

- 12V rechargeable battery assembly.
    
- 12V external power adapter.
    
- Regulated power rails for the required subsystems.
    
- Portable battery/power assembly for the follower arm and rover configuration.
    

---

# 3. Functional Requirements

# 3.1 SYS-01: Leader Arm Subsystem

## 3.1.1 Purpose

The leader arm is the human-operated input device. Its primary responsibility is to capture the angular position of its six mechanical joints and provide this information to the main computing system.

The leader arm shall remain passive and shall not perform autonomous movements.

## 3.1.2 Functional Requirements

| ID        | Requirement                                                                                                                       | Priority |
| --------- | --------------------------------------------------------------------------------------------------------------------------------- | -------- |
| LDR-F-001 | The leader arm shall support six independently measured mechanical joints.                                                        | Must     |
| LDR-F-002 | Each joint shall have an associated AS5600 magnetic encoder.                                                                      | Must     |
| LDR-F-003 | The system shall acquire angular measurements from all six encoders.                                                              | Must     |
| LDR-F-004 | The ESP32 shall communicate with the six encoders through the TCA9548A I²C multiplexer.                                           | Must     |
| LDR-F-005 | The ESP32 shall periodically acquire and update all six joint measurements.                                                       | Must     |
| LDR-F-006 | The system shall convert raw encoder readings into calibrated joint-angle values.                                                 | Must     |
| LDR-F-007 | The system shall support an individual zero/reference position for each joint.                                                    | Must     |
| LDR-F-008 | The system shall apply the required direction, offset, and scale calibration to each joint.                                       | Must     |
| LDR-F-009 | The system shall detect invalid or unavailable encoder readings.                                                                  | Must     |
| LDR-F-010 | The ESP32 shall transmit the six calibrated joint positions to the main computing system.                                         | Must     |
| LDR-F-011 | The transmitted measurements shall include sufficient information to identify their validity and freshness.                       | Must     |
| LDR-F-012 | The leader subsystem shall not generate autonomous joint movements.                                                               | Must     |
| LDR-F-013 | The leader ESP32 shall sequentially select and acquire measurements from all six AS5600 encoders through the TCA9548A multiplexer | Must     |
| LDR-F-014 | The leader ESP32 shall validate the measurements and associate them with an acquisition timestamp or cycle identifier             |          |

## 3.1.3 Expected Output

The leader subsystem shall provide a six-dimensional joint-state representation:

`[q1, q2, q3, q4, q5, q6]`

Each value represents the calibrated angular position of its corresponding mechanical joint.

The values shall be published through the system communication architecture as leader joint states.

## 3.1.4 Acceptance Criteria

The subsystem shall be considered functional when:

- All six encoders can be read independently.
    
- Moving one joint produces the corresponding joint-state change.
    
- Unmoved joints do not produce unintended large changes.
    
- Calibration offsets and direction corrections are applied correctly.
    
- Encoder communication failures can be detected.
    
- The measured positions are transmitted continuously while the system is operating.
    

---

# 3.2 SYS-02: Follower Arm Subsystem

## 3.2.1 Purpose

The follower arm is the physical execution mechanism. It receives joint commands from the main computing system and translates them into servo movements.

The follower shall support real-time mirroring, recorded trajectory execution, and vision-guided manipulation.

## 3.2.2 Functional Requirements

|ID|Requirement|Priority|
|---|---|---|
|FLW-F-001|The follower arm shall provide six independently controlled joints.|Must|
|FLW-F-002|Each joint shall be actuated using an MG996R positional servo.|Must|
|FLW-F-003|The follower ESP32 shall communicate with the PCA9685 servo driver.|Must|
|FLW-F-004|The system shall convert received joint commands into corresponding servo position commands.|Must|
|FLW-F-005|The system shall support individual calibration offsets and direction mapping for each joint.|Must|
|FLW-F-006|The system shall enforce configured joint position limits.|Must|
|FLW-F-007|The system shall reject invalid or out-of-range joint commands.|Must|
|FLW-F-008|The follower shall execute valid joint commands received from the main computing system.|Must|
|FLW-F-009|The follower shall support simultaneous control of its six servos.|Must|
|FLW-F-010|The follower ESP32 shall monitor command freshness and communication status.|Must|
|FLW-F-011|The follower shall enter a defined safe state when valid commands are no longer received.|Must|
|FLW-F-012|The follower shall support movement sequences received from the Teach & Repeat subsystem.|Must|
|FLW-F-013|The follower shall support movement commands generated by the vision-guided manipulation subsystem.|Must|
|FLW-F-014|The follower arm shall be mechanically portable between the rover and stationary mounting configuration.|Must|
|FLW-F-015|The follower power assembly shall be portable with the follower arm.|Must|

## 3.2.3 Joint Mapping

The follower shall use a configurable mapping between leader joint measurements and follower servo positions.

The mapping shall account for:

- Different mechanical joint orientations.
    
- Servo angular range.
    
- Mechanical zero positions.
    
- Joint direction.
    
- Joint limits.
    
- Calibration offsets.
    

The system shall not assume that identical numerical encoder and servo angles always represent identical physical movements.

## 3.2.4 Servo Command Execution

The follower controller shall:

1. Receive the desired joint positions.
    
2. Validate the command.
    
3. Apply joint calibration and mechanical limits.
    
4. Generate the corresponding PCA9685 PWM commands.
    
5. Update the servo outputs.
    
6. Report command execution status.
    

The servo controller shall not depend on continuous network communication to generate individual PWM pulses. PWM generation shall be handled locally by the PCA9685.

## 3.2.5 Acceptance Criteria

- All six servos can be controlled independently.
    
- The follower can execute a valid six-joint command.
    
- Joint calibration produces the intended physical movement.
    
- Invalid commands are rejected.
    
- Mechanical limits are respected.
    
- Communication loss results in the defined safe behavior.
    
- The arm can be detached and remounted without requiring a change to its logical joint mapping.
    

**Engineering note:** MG996R servos are positional actuators, not absolute joint-feedback sensors. The MVP shall not claim that commanded servo angles are verified physical joint angles unless additional feedback is introduced. Encoder feedback exists on the leader, not currently on the follower.

---

# 3.3 SYS-03: Rover Subsystem

## 3.3.1 Purpose

The rover provides mobility for the robotic manipulation system.

It shall support controlled movement, wheel-speed regulation, rotation, and basic heading feedback.

The rover shall initially support four primary movement commands:

- Forward.
    
- Backward.
    
- Left rotation.
    
- Right rotation.
    

The architecture shall allow future extension to continuous curved-path motion and arbitrary linear/angular velocity commands.

## 3.3.2 Functional Requirements

|ID|Requirement|Priority|
|---|---|---|
|ROV-F-001|The rover shall use six JGB37-520 geared DC motors.|Must|
|ROV-F-002|Each motor shall provide quadrature encoder feedback.|Must|
|ROV-F-003|The rover shall support independent acquisition of all six motor encoder measurements.|Must|
|ROV-F-004|The rover shall use a dedicated ESP32 for low-level motor control.|Must|
|ROV-F-005|The ESP32 shall generate the required PWM motor-control signals.|Must|
|ROV-F-006|The ESP32 shall control motor direction through the H-bridge drivers.|Must|
|ROV-F-007|The rover shall support forward and backward movement.|Must|
|ROV-F-008|The rover shall support left and right rotation.|Must|
|ROV-F-009|The rover shall measure individual motor rotation using encoder feedback.|Must|
|ROV-F-010|The rover shall calculate actual motor or wheel speed from encoder measurements.|Must|
|ROV-F-011|The rover shall implement closed-loop wheel-speed regulation.|Must|
|ROV-F-012|The rover shall support individual wheel-speed PID control when the driver topology permits independent actuation.|Architecture requirement|
|ROV-F-013|The rover shall support group-based wheel-speed regulation if multiple motors share a driver channel.|Must|
|ROV-F-014|The rover shall acquire accelerometer and gyroscope measurements from the IMU.|Must|
|ROV-F-015|The rover shall estimate its angular velocity and short-term yaw change using IMU measurements.|Must|
|ROV-F-016|The rover shall use IMU feedback to support controlled rotation and heading correction.|Must|
|ROV-F-017|The rover shall avoid relying exclusively on fixed-duration motor commands to complete a requested rotation.|Must|
|ROV-F-018|The ESP32 shall transmit wheel measurements, IMU measurements, and controller status to the Raspberry Pi.|Must|
|ROV-F-019|The rover shall stop or enter a defined safe state if valid movement commands are lost.|Must|
|ROV-F-020|The rover shall support a configurable maximum speed and acceleration limit.|Must|
|ROV-F-021|The rover shall report motor-control faults and sensor faults.|Must|
|ROV-F-022|The rover shall support future curved-path motion through linear and angular velocity commands.|Future-ready|

## 3.3.3 Wheel-Speed Control

The rover shall implement local closed-loop wheel-speed regulation.

For each controllable wheel or motor group:

1. Receive a target wheel speed.
    
2. Measure actual rotation using the encoder.
    
3. Calculate the speed error.
    
4. Execute the corresponding PID controller.
    
5. Adjust PWM.
    
6. Repeat the control cycle.
    

The feedback loop shall execute locally on the rover ESP32.

The Raspberry Pi shall not be required to calculate individual motor PWM updates.

## 3.3.4 Heading and Rotation Control

The rover shall use its IMU to measure angular velocity and estimate yaw changes.

For controlled rotation:

1. Receive a requested angular displacement.
    
2. Establish a reference yaw.
    
3. Estimate the current yaw change.
    
4. Calculate the difference between requested and estimated rotation.
    
5. Adjust left/right wheel-speed targets.
    
6. Reduce turning speed as the target is approached.
    
7. Stop or settle when the configured completion criteria are satisfied.
    

The system shall account for gyro bias and angular wraparound.

Because the current IMU has no magnetometer, the MVP shall not claim reliable long-term absolute compass heading.

## 3.3.5 Curved-Path Readiness

The rover shall be architected to support differential/skid-steer motion commands.

The intended future interface shall include:

- Desired linear velocity.
    
- Desired angular velocity.
    

The corresponding left and right wheel velocities shall be calculated using the rover's calibrated geometry.

For a differential-drive approximation:

`v_left = v - (omega × W / 2)`

`v_right = v + (omega × W / 2)`

Where:

- `v` is desired linear velocity.
    
- `omega` is desired angular velocity.
    
- `W` is effective track width.
    

The MVP shall establish reliable wheel-speed control and basic heading feedback before advanced trajectory tracking is introduced.

---

# 3.4 SYS-04: Main Computing Subsystem — Raspberry Pi 4B

## 3.4.1 Purpose

The Raspberry Pi shall act as the main computing and coordination unit.

It shall host the primary ROS 2 environment, coordinate subsystem communication, execute high-level system logic, and process rover webcam data.

It shall not be responsible for time-critical PWM generation or individual wheel-speed PID execution.

## 3.4.2 Functional Requirements

|ID|Requirement|Priority|
|---|---|---|
|CMP-F-001|The Raspberry Pi shall host the primary ROS 2 environment.|Must|
|CMP-F-002|The Raspberry Pi shall coordinate communication between the leader, follower, and rover subsystems.|Must|
|CMP-F-003|The Raspberry Pi shall receive leader joint-state measurements.|Must|
|CMP-F-004|The Raspberry Pi shall process leader joint states and generate corresponding follower commands.|Must|
|CMP-F-005|The Raspberry Pi shall support the Real-Time Mirroring operational mode.|Must|
|CMP-F-006|The Raspberry Pi shall support recording leader movement sequences.|Must|
|CMP-F-007|The Raspberry Pi shall support replaying recorded joint trajectories.|Must|
|CMP-F-008|The Raspberry Pi shall receive rover encoder and IMU measurements.|Must|
|CMP-F-009|The Raspberry Pi shall send high-level movement commands to the rover ESP32.|Must|
|CMP-F-010|The Raspberry Pi shall host the rover webcam processing pipeline.|Must|
|CMP-F-011|The Raspberry Pi shall coordinate vision outputs with follower manipulation commands.|Must|
|CMP-F-012|The Raspberry Pi shall manage system operating modes.|Must|
|CMP-F-013|The Raspberry Pi shall monitor subsystem availability and communication health.|Must|
|CMP-F-014|The Raspberry Pi shall provide a consistent interface for future autonomous navigation and trajectory tracking.|Future-ready|
|CMP-F-015|The Raspberry Pi shall support the micro-ROS Agent if micro-ROS is selected for the ESP32 communication architecture.|Proposed|

## 3.4.3 Main Software Responsibilities

The Raspberry Pi shall contain logically separated software components:

- Leader interface.
    
- Follower command generation.
    
- Joint calibration and mapping.
    
- Teach & Repeat manager.
    
- Rover communication interface.
    
- Vision processing.
    
- Manipulation task coordinator.
    
- Operating-mode manager.
    
- System monitoring and diagnostics.
    

The software architecture shall avoid coupling high-level task logic directly to low-level hardware drivers.

---

# 3.5 SYS-05: Vision Subsystem

## 3.5.1 Purpose

The MVP vision subsystem shall use a USB webcam connected permanently to the Raspberry Pi.

Its responsibility is to detect objects in the rover's operating environment and provide the information required for object localization and manipulation.

The MVP vision system shall not depend on the excluded Jetson or RGB-D cameras.

## 3.5.2 Functional Requirements

|ID|Requirement|Priority|
|---|---|---|
|VIS-F-001|The vision subsystem shall acquire image frames from the rover-mounted USB webcam.|Must|
|VIS-F-002|The webcam shall be connected to the Raspberry Pi.|Must|
|VIS-F-003|The system shall detect supported target objects in the camera image.|Must|
|VIS-F-004|The system shall identify the image coordinates of detected objects.|Must|
|VIS-F-005|The system shall provide object detection confidence information.|Must|
|VIS-F-006|The system shall transform image coordinates into the required robot coordinate representation.|Must|
|VIS-F-007|The system shall use camera calibration information when calculating object position.|Must|
|VIS-F-008|The system shall provide object position information to the manipulation coordinator.|Must|
|VIS-F-009|The system shall verify that a target detection is sufficiently reliable before initiating manipulation.|Must|
|VIS-F-010|The system shall report unavailable or invalid camera data.|Must|
|VIS-F-011|The system shall support future replacement or extension of the perception pipeline without changing the follower's low-level servo firmware.|Future-ready|

## 3.5.3 Coordinate Calibration

The vision subsystem shall distinguish between:

- Image coordinates.
    
- Camera coordinates.
    
- Rover coordinates.
    
- Follower base coordinates.
    

The system shall maintain the required camera-to-robot calibration.

A detected image location alone shall not be treated as a complete three-dimensional object position.

**Important MVP limitation:** A conventional monocular webcam does not directly provide depth. The MVP must establish a practical depth-estimation method, such as a known workspace plane, known object dimensions, calibrated geometry, or another validated approach. If reliable 3D localization cannot be demonstrated, the initial vision milestone shall be limited to 2D detection and controlled manipulation on a known plane.

## 3.5.4 Acceptance Criteria

- The webcam provides stable image acquisition.
    
- Supported objects are detected under defined lighting conditions.
    
- Detection coordinates are consistent with the calibration reference.
    
- Object localization error is measured and documented.
    
- The manipulation coordinator receives valid object position estimates.
    
- Invalid or low-confidence detections do not trigger uncontrolled arm movements.
    

---

# 3.6 SYS-06: Communication Subsystem

## 3.6.1 Purpose

The communication subsystem shall provide structured data exchange between the Raspberry Pi and the three ESP32 controllers.

The system shall maintain a consistent high-level ROS-based communication architecture while allowing suitable local transports for each embedded controller.

## 3.6.2 Communication Architecture

The proposed communication arrangement is:

|Connection|Proposed Communication|
|---|---|
|Leader ESP32 ↔ Raspberry Pi|micro-ROS over Wi-Fi, subject to validation|
|Follower ESP32 ↔ Raspberry Pi|micro-ROS over Wi-Fi, subject to validation|
|Rover ESP32 ↔ Raspberry Pi|UART / USB serial|
|Raspberry Pi ↔ Webcam|USB|
|Leader ESP32 ↔ Encoders|Local I²C through TCA9548A|
|Follower ESP32 ↔ PCA9685|Local I²C|
|Rover ESP32 ↔ IMU|Local I²C or SPI, subject to selection|
|Rover ESP32 ↔ Motor drivers|Local GPIO/PWM|

The exact transport and protocol configuration shall be confirmed during communication integration.

## 3.6.3 Functional Requirements

|ID|Requirement|Priority|
|---|---|---|
|COM-F-001|The system shall provide a communication interface between the Raspberry Pi and each ESP32.|Must|
|COM-F-002|The system shall transmit leader joint states to the Raspberry Pi.|Must|
|COM-F-003|The system shall transmit follower joint commands to the follower ESP32.|Must|
|COM-F-004|The system shall transmit rover movement commands to the rover ESP32.|Must|
|COM-F-005|The rover ESP32 shall return encoder and IMU measurements.|Must|
|COM-F-006|Messages shall contain sufficient information to identify their source and intended function.|Must|
|COM-F-007|The system shall detect communication timeouts.|Must|
|COM-F-008|The system shall identify stale or invalid commands.|Must|
|COM-F-009|The system shall prevent stale commands from being executed indefinitely.|Must|
|COM-F-010|The communication architecture shall support future addition of a Jetson ROS 2 computer.|Future-ready|
|COM-F-011|Time-sensitive motor and servo hardware loops shall execute locally rather than depend on network round trips.|Must|

## 3.6.4 Proposed ROS 2 Interfaces

The following names are initial interface proposals, not finalized message definitions.

|Interface|Purpose|
|---|---|
|`/leader/joint_states`|Leader arm measurements|
|`/follower/joint_commands`|Follower target positions|
|`/follower/status`|Follower execution and health status|
|`/rover/command`|High-level rover movement commands|
|`/rover/encoder_states`|Six encoder measurements|
|`/rover/imu`|IMU measurements|
|`/rover/odometry`|Estimated rover movement|
|`/system/operating_mode`|Current operating mode|
|`/vision/detected_objects`|Object detection results|
|`/system/diagnostics`|System health and faults|

Continuous sensor measurements shall generally use topics.

Configuration and mode changes may use services.

Long-running operations such as trajectory execution or picking may use ROS 2 actions.

---

# 3.7 SYS-07: Power Subsystem

## 3.7.1 Purpose

The power subsystem shall provide the electrical energy required by the rover, follower arm, and computing hardware.

The power architecture shall support portable operation of the follower arm and its associated power assembly.

## 3.7.2 Functional Requirements

|ID|Requirement|Priority|
|---|---|---|
|PWR-F-001|The system shall provide a 12V primary power source for the applicable subsystems.|Must|
|PWR-F-002|The system shall provide regulated voltage rails for the Raspberry Pi and embedded controllers.|Must|
|PWR-F-003|The follower servos shall receive power from a dedicated regulated servo power rail.|Must|
|PWR-F-004|The servo power rail shall be electrically suitable for the combined servo load.|Must|
|PWR-F-005|The system shall prevent servo current from exceeding the selected regulator's safe operating limits.|Must|
|PWR-F-006|The system shall provide appropriate motor power distribution.|Must|
|PWR-F-007|The system shall provide suitable protection against overcurrent and short circuits.|Must|
|PWR-F-008|The system shall maintain appropriate grounding and electrical reference between interconnected controllers and drivers.|Must|
|PWR-F-009|The follower power assembly shall be removable and portable with the follower arm.|Must|
|PWR-F-010|The system shall support external 12V power operation where applicable.|Must|
|PWR-F-011|The power architecture shall support safe startup and shutdown procedures.|Must|

## 3.7.3 Engineering Constraints

The power design shall be validated against:

- Combined motor startup and stall currents.
    
- Servo startup and stall currents.
    
- Raspberry Pi peak current demand.
    
- ESP32 operating requirements.
    
- Voltage regulator thermal limits.
    
- Battery discharge capability.
    
- Connector and wire current ratings.
    

The currently considered XL4015 5A converters shall not be assumed sufficient for six MG996R servos without a verified load calculation and thermal assessment.

The motor supply shall be sized based on the actual motor electrical specifications and worst-case operating conditions.

---

# 3.8 SYS-08: System Integration and Operating Modes

## 3.8.1 Purpose

The system integration subsystem shall coordinate the individual subsystems and provide consistent behavior across the supported operational modes.

## 3.8.2 Operational Mode Requirements

### Mode 1: Real-Time Mirroring

|ID|Requirement|
|---|---|
|INT-F-001|The system shall acquire leader joint positions continuously.|
|INT-F-002|The system shall transmit the acquired joint states to the Raspberry Pi.|
|INT-F-003|The Raspberry Pi shall convert leader joint states into follower joint commands.|
|INT-F-004|The follower shall execute the received commands.|
|INT-F-005|The follower shall reproduce the leader movement within defined joint-position and timing tolerances.|
|INT-F-006|The system shall detect loss of leader or follower communication.|
|INT-F-007|The system shall prevent uncontrolled follower motion when valid commands are unavailable.|

### Mode 2: Teach & Repeat

|ID|Requirement|
|---|---|
|INT-F-008|The system shall record time-associated leader joint measurements.|
|INT-F-009|The system shall allow a recording session to be started and stopped.|
|INT-F-010|The system shall store the recorded trajectory.|
|INT-F-011|The system shall allow a stored trajectory to be selected for execution.|
|INT-F-012|The system shall replay the selected trajectory on the follower arm.|
|INT-F-013|The system shall preserve the recorded sequence order and timing information.|
|INT-F-014|The system shall validate stored joint positions against follower joint limits before execution.|
|INT-F-015|The system shall support stopping a replay operation.|
|INT-F-016|The system shall report successful completion or execution failure.|

### Mode 3: Vision-Guided Picking

|ID|Requirement|
|---|---|
|INT-F-017|The system shall acquire images from the rover webcam.|
|INT-F-018|The system shall identify a supported target object.|
|INT-F-019|The system shall estimate the target position in the robot coordinate system using the validated MVP localization method.|
|INT-F-020|The system shall generate or select a valid manipulation sequence for the target.|
|INT-F-021|The follower shall execute the manipulation sequence.|
|INT-F-022|The system shall report the status of the picking operation.|
|INT-F-023|The system shall prevent manipulation if the target position or required calibration is invalid.|
|INT-F-024|The system shall support the rover-mounted follower configuration.|

The first MVP demonstration may use a controlled workspace, known object classes, known object placement constraints, and a predefined grasp sequence.

General-purpose grasp planning is not required for the initial MVP.

### Mode 4: Basic Rover Movement

|ID|Requirement|
|---|---|
|INT-F-025|The system shall accept forward movement commands.|
|INT-F-026|The system shall accept backward movement commands.|
|INT-F-027|The system shall accept left rotation commands.|
|INT-F-028|The system shall accept right rotation commands.|
|INT-F-029|The system shall use encoder feedback for wheel-speed regulation.|
|INT-F-030|The system shall use IMU feedback for controlled rotation and heading estimation.|
|INT-F-031|The system shall stop the rover when a stop command is received.|
|INT-F-032|The system shall stop the rover or enter a defined safe state when valid movement commands are lost.|

### Future Mode: Continuous Curved-Path Motion

|ID|Requirement|
|---|---|
|FUT-F-001|The system shall support desired linear and angular velocity commands.|
|FUT-F-002|The rover shall calculate corresponding left/right wheel-speed targets.|
|FUT-F-003|The system shall use wheel-speed feedback to execute curved movement.|
|FUT-F-004|The system shall use IMU and odometry feedback to improve trajectory tracking.|
|FUT-F-005|The system shall support joystick-based analog movement commands.|

These requirements are architectural objectives, not mandatory MVP acceptance criteria.

---

# 4. Non-Functional and System-Level Requirements

In addition to functional behavior, the system shall satisfy the following engineering requirements.

## 4.1 Timing and Performance

|ID|Requirement|
|---|---|
|NFR-001|The rover wheel-speed control loop shall execute locally on the rover ESP32.|
|NFR-002|The leader shall provide sufficiently frequent joint-state updates for smooth mirroring.|
|NFR-003|The follower shall execute joint commands without requiring network-dependent PWM generation.|
|NFR-004|Communication latency and jitter shall be measured during integration.|
|NFR-005|The system shall define and validate command timeout thresholds.|
|NFR-006|The system shall define measurable performance targets for mirroring, replay, wheel-speed regulation, and rotation accuracy before final acceptance testing.|

Exact control frequencies and latency limits shall be established after hardware characterization.

## 4.2 Reliability

|ID|Requirement|
|---|---|
|NFR-007|Each subsystem shall detect its relevant sensor and communication faults.|
|NFR-008|Invalid measurements shall not silently be treated as valid measurements.|
|NFR-009|The system shall provide a defined response to controller resets and communication failures.|
|NFR-010|The system shall prevent unintended actuator movement following an uncontrolled restart.|
|NFR-011|The system shall provide diagnostic information sufficient to identify the source of a subsystem failure.|

## 4.3 Safety

|ID|Requirement|
|---|---|
|NFR-012|The rover shall have an emergency motor shutdown mechanism.|
|NFR-013|The follower shall have a defined emergency stop or servo-output disable mechanism.|
|NFR-014|Loss of communication shall not result in indefinite execution of the last movement command.|
|NFR-015|Joint commands shall be validated against configured mechanical limits.|
|NFR-016|Motor and servo power circuits shall have appropriate electrical protection.|
|NFR-017|The system shall provide a safe initialization procedure before enabling actuators.|
|NFR-018|Emergency stop behavior shall not depend exclusively on the Raspberry Pi or wireless communication.|

The physical emergency-stop design and exact safe state of each actuator shall be finalized before physical integration.

## 4.4 Maintainability and Modularity

|ID|Requirement|
|---|---|
|NFR-019|Each ESP32 shall maintain a logically independent firmware responsibility.|
|NFR-020|High-level ROS 2 software shall remain separated from low-level hardware-control logic.|
|NFR-021|Calibration values shall be configurable without requiring changes to the main control algorithms.|
|NFR-022|Each subsystem shall be testable independently.|
|NFR-023|The architecture shall support future integration of additional perception and computing hardware.|
|NFR-024|Interfaces between subsystems shall be documented and version-controlled.|

---

# 5. Integration Strategy and Development Phases

Integration shall follow a staged approach. Each phase shall have its own exit criteria before the next integration stage begins.

## Phase 0 — System Preparation and Interface Definition

**Objective:** Establish the system baseline before hardware integration.

Activities:

- Confirm the hardware inventory.
    
- Define subsystem responsibilities.
    
- Define electrical interfaces and voltage requirements.
    
- Define communication interfaces.
    
- Define joint naming and coordinate conventions.
    
- Define motor naming and wheel arrangement.
    
- Define operating modes.
    
- Define initial safety requirements.
    
- Establish the software repository and version-control structure.
    

Deliverables:

- Approved system architecture.
    
- Subsystem interface document.
    
- Preliminary power budget.
    
- Initial ROS 2 interface definitions.
    
- System-level test plan.
    
- Open engineering decision register.
    

**Exit criteria:** Each subsystem has a documented interface and a clear responsibility.

## Phase 1 — Leader Arm Development

**Objective:** Validate acquisition of six independent leader joint positions.

Integration activities:

1. Connect the AS5600 encoders through the TCA9548A.
    
2. Validate I²C communication.
    
3. Develop leader ESP32 acquisition firmware.
    
4. Validate all six angular measurements.
    
5. Implement calibration and zero-reference handling.
    
6. Validate encoder measurement stability.
    
7. Establish communication with the Raspberry Pi.
    
8. Publish leader joint states through the selected communication architecture.
    

Deliverables:

- Functional leader arm.
    
- Six calibrated joint-state measurements.
    
- Leader ESP32 firmware.
    
- Validated leader communication interface.
    

**Exit criteria:** All six joints can be moved independently, measured, calibrated, and transmitted reliably.

## Phase 2 — Follower Arm Development

**Objective:** Validate independent control of all six follower joints.

Integration activities:

1. Connect the six MG996R servos to the PCA9685.
    
2. Validate the dedicated servo power supply.
    
3. Develop follower ESP32 firmware.
    
4. Establish servo-to-joint mapping.
    
5. Implement position limits.
    
6. Implement command validation.
    
7. Implement communication timeout behavior.
    
8. Receive test joint commands from the Raspberry Pi.
    
9. Validate six-joint simultaneous movement.
    

Deliverables:

- Functional follower arm.
    
- Six-channel servo-control system.
    
- Follower ESP32 firmware.
    
- Joint calibration configuration.
    
- Follower command interface.
    

**Exit criteria:** All six servos respond to valid commands and respect configured mechanical limits.

## Phase 3 — Leader/Follower Integration

**Objective:** Establish complete real-time arm mirroring.

Integration activities:

1. Connect the leader and follower to the Raspberry Pi communication architecture.
    
2. Receive leader joint states.
    
3. Implement leader-to-follower joint mapping.
    
4. Implement command validation.
    
5. Transmit commands to the follower.
    
6. Measure end-to-end response latency.
    
7. Validate simultaneous six-joint movement.
    
8. Validate communication-loss behavior.
    

Deliverables:

- Real-time mirroring functionality.
    
- Joint mapping and calibration configuration.
    
- End-to-end communication validation.
    
- Mirroring performance report.
    

**Exit criteria:** Human movement of the leader produces corresponding follower movement within the agreed performance tolerances.

## Phase 4 — Teach & Repeat Integration

**Objective:** Implement recording and replay of leader movements.

Integration activities:

1. Implement trajectory recording.
    
2. Store timestamped joint measurements.
    
3. Implement recording start/stop.
    
4. Implement trajectory storage and selection.
    
5. Validate trajectory data.
    
6. Implement replay execution.
    
7. Implement replay stop and completion handling.
    
8. Test repeated execution of stored trajectories.
    

Deliverables:

- Trajectory recording subsystem.
    
- Trajectory storage format.
    
- Replay controller.
    
- Teach & Repeat demonstration.
    

**Exit criteria:** A recorded leader movement can be reproduced by the follower repeatedly, within the defined motion and timing tolerances.

## Phase 5 — Rover Low-Level Development

**Objective:** Establish reliable and measurable rover movement.

Integration activities:

1. Confirm motor-driver topology.
    
2. Validate motor power distribution.
    
3. Connect the six motors and their encoders.
    
4. Connect the IMU.
    
5. Develop rover ESP32 firmware.
    
6. Validate individual encoder acquisition.
    
7. Implement wheel-speed calculations.
    
8. Implement wheel-speed PID control.
    
9. Implement direction and PWM control.
    
10. Implement basic movement commands.
    
11. Implement controlled rotation using IMU feedback.
    
12. Implement motor safety timeout behavior.
    

Deliverables:

- Functional rover.
    
- Rover ESP32 firmware.
    
- Wheel-speed control.
    
- IMU acquisition and calibration.
    
- Basic movement and rotation functionality.
    
- Rover communication interface.
    

**Exit criteria:**

- Forward and backward movement work reliably.
    
- Left and right rotation work reliably.
    
- Wheel-speed regulation responds to encoder feedback.
    
- Rotation completion is based on sensor feedback, not fixed-duration commands.
    
- Communication loss results in the defined safe state.
    

## Phase 6 — Rover and ROS 2 Integration

**Objective:** Establish high-level rover control through the Raspberry Pi.

Integration activities:

1. Configure the Raspberry Pi ROS 2 environment.
    
2. Establish communication with the rover ESP32.
    
3. Define rover command interfaces.
    
4. Receive encoder and IMU measurements.
    
5. Implement rover status reporting.
    
6. Integrate movement commands into the system operating-mode architecture.
    
7. Validate communication timing.
    
8. Validate recovery from communication interruptions.
    

Deliverables:

- ROS 2 rover interface.
    
- Raspberry Pi rover-control node.
    
- Encoder and IMU data interfaces.
    
- Basic rover control through the main computing unit.
    

**Exit criteria:** The Raspberry Pi can command the rover and receive its sensor feedback without taking responsibility for low-level motor-control timing.

## Phase 7 — Vision Subsystem Development

**Objective:** Establish reliable object detection and localization using the rover webcam.

Integration activities:

1. Connect the webcam to the Raspberry Pi.
    
2. Validate image acquisition.
    
3. Establish camera calibration.
    
4. Implement target-object detection.
    
5. Extract image coordinates.
    
6. Implement the selected MVP depth/localization method.
    
7. Transform object coordinates into the follower base coordinate frame.
    
8. Validate localization accuracy.
    
9. Publish detected-object information to ROS 2.
    

Deliverables:

- Functional webcam pipeline.
    
- Camera calibration.
    
- Object detection module.
    
- Object localization module.
    
- ROS 2 vision interface.
    

**Exit criteria:** Supported objects can be detected and localized within the defined workspace with measured accuracy.

## Phase 8 — Full System Integration

**Objective:** Demonstrate the complete MVP as one coordinated robotic system.

Integration activities:

1. Integrate the leader and follower.
    
2. Integrate the rover.
    
3. Integrate the webcam and vision pipeline.
    
4. Integrate the Teach & Repeat manager.
    
5. Implement system operating-mode management.
    
6. Implement manipulation task coordination.
    
7. Validate portable follower mounting and power configuration.
    
8. Validate emergency-stop and communication-loss behavior.
    
9. Execute complete system demonstrations.
    
10. Document known limitations and unresolved issues.
    

Deliverables:

- Integrated MVP.
    
- Complete system demonstration.
    
- System integration test report.
    
- Known limitations and risk register.
    
- Final MVP acceptance report.
    

**Exit criteria:** All mandatory MVP functions pass their acceptance tests.

---

# 6. System-Level Acceptance Tests

The following tests shall be used to evaluate the completed MVP.

|Test ID|Test Description|Expected Result|
|---|---|---|
|SAT-001|Move each leader joint individually.|Corresponding encoder measurement changes correctly.|
|SAT-002|Move all six leader joints simultaneously.|All six measurements are acquired and transmitted.|
|SAT-003|Send a six-joint command to the follower.|All six servos execute the corresponding movement.|
|SAT-004|Operate the leader and follower simultaneously.|Follower mirrors leader movement within agreed tolerances.|
|SAT-005|Record a leader movement sequence.|Timestamped joint measurements are stored.|
|SAT-006|Replay a recorded sequence.|Follower reproduces the recorded trajectory.|
|SAT-007|Repeat the same trajectory multiple times.|Each replay follows the stored sequence within tolerance.|
|SAT-008|Command rover forward movement.|Rover moves forward with encoder-based speed regulation.|
|SAT-009|Command rover backward movement.|Rover moves backward with encoder-based speed regulation.|
|SAT-010|Command a left rotation.|Rover rotates left and stops based on measured rotation.|
|SAT-011|Command a right rotation.|Rover rotates right and stops based on measured rotation.|
|SAT-012|Introduce a difference in wheel loading.|Wheel-speed feedback responds to the resulting speed error.|
|SAT-013|Interrupt rover communication.|Rover enters its defined safe state.|
|SAT-014|Interrupt follower communication.|Follower enters its defined safe state.|
|SAT-015|Detect a supported target object.|Vision system provides valid object detection information.|
|SAT-016|Localize a target in the defined workspace.|System estimates its position within the required accuracy.|
|SAT-017|Execute a picking operation.|Follower executes the selected manipulation sequence.|
|SAT-018|Remove and remount the follower assembly.|System can resume operation after required mounting and calibration checks.|
|SAT-019|Trigger emergency stop.|Relevant actuator power/control is disabled according to the safety design.|
|SAT-020|Restart the system after a fault.|System requires the defined safe initialization procedure before movement resumes.|

All acceptance tests shall have documented procedures, test conditions, expected results, actual results, and pass/fail status.

Numerical performance limits shall be approved before final system acceptance.

---

# 7. Open Engineering Decisions

The following decisions remain intentionally unresolved and shall be closed during the appropriate development phases.

|ID|Decision|Required Investigation|
|---|---|---|
|OED-001|Motor-driver topology|Confirm one channel per motor or grouped motor channels; maximum three H-bridge drivers currently considered.|
|OED-002|Motor current capacity|Calculate startup and stall current for individual motors and grouped configurations.|
|OED-003|Encoder acquisition|Verify ESP32 hardware resources and maximum quadrature pulse rates for six encoders.|
|OED-004|Motor control frequency|Establish an appropriate wheel-speed PID sampling frequency.|
|OED-005|PID structure|Define individual versus grouped wheel-speed control and outer heading-control strategy.|
|OED-006|IMU sensor fusion|Determine the initial yaw estimation and encoder-odometry integration approach.|
|OED-007|ROS 2 transport|Validate micro-ROS over Wi-Fi for leader and follower communication.|
|OED-008|Rover transport|Finalize UART or USB serial protocol between Raspberry Pi and rover ESP32.|
|OED-009|Servo power|Validate regulator capacity for six MG996R servos under realistic peak loads.|
|OED-010|Camera mounting|Finalize webcam position, orientation, and mast arrangement.|
|OED-011|Object localization|Select and validate the monocular camera depth-estimation method.|
|OED-012|Follower mounting|Finalize the mechanical attachment and repeatable positioning mechanism.|
|OED-013|Emergency stop|Define physical E-stop implementation and safe behavior for each actuator subsystem.|
|OED-014|Desk-side operation|Define future follower communication and control arrangement when the follower is used away from the rover.|
|OED-015|Curved-path motion|Define the future linear/angular velocity interface and trajectory-tracking controller.|
|OED-016|Performance targets|Approve latency, repeatability, positioning, speed, and rotation tolerances.|

---

# 8. MVP Completion Definition

The MVP shall be considered complete when the integrated system demonstrates the following capabilities:

**A. Manipulation**

- The leader arm captures six independent joint movements.
    
- The follower arm reproduces the leader's movements in real time.
    
- The system records and replays leader movement sequences.
    

**B. Mobile Platform**

- The rover supports forward, backward, left rotation, and right rotation.
    
- The rover regulates wheel speed using encoder feedback.
    
- The rover uses IMU measurements for controlled rotation and heading estimation.
    
- The rover operates independently of Raspberry Pi timing for low-level motor control.
    

**C. Vision**

- The rover webcam detects supported objects.
    
- The system estimates target positions within the validated workspace.
    
- The follower executes a controlled picking sequence based on the detected target.
    

**D. System Integration**

- The Raspberry Pi coordinates the leader, follower, rover, and vision subsystems.
    
- ROS 2 provides the high-level communication architecture.
    
- Subsystems report their operational status.
    
- Communication failures and actuator faults produce defined safe behavior.
    
- The follower can be transferred between rover and stationary configurations.
    

---

# 9. Future Development Roadmap

The architecture shall preserve the possibility of introducing the following capabilities after the MVP:

1. NVIDIA Jetson Xavier integration.
    
2. Kinect or Orbbec RGB-D perception.
    
3. Desk-side vision-guided manipulation.
    
4. Continuous curved-path rover movement.
    
5. Analog joystick control.
    
6. Autonomous rover navigation.
    
7. Advanced trajectory planning.
    
8. AI-assisted object manipulation.
    
9. Chess, XO, drawing, and other application-specific tasks.
    
10. More advanced coordinated human/AI manipulation.
    

These extensions shall reuse the established subsystem interfaces wherever practical.

---

# 10. Engineering Baseline Statement

The MVP shall be developed as a modular robotic system with distributed low-level control and centralized high-level coordination.

The leader ESP32 shall acquire joint measurements. The follower ESP32 shall execute servo commands. The rover ESP32 shall manage motor control, encoder feedback, and IMU acquisition. The Raspberry Pi shall coordinate the system through ROS 2 and execute high-level logic and vision processing.

The system shall prioritize reliable subsystem operation, measurable feedback, safe actuator behavior, and well-defined interfaces before introducing advanced autonomy.

**The primary engineering objective of the MVP is not simply to demonstrate that the hardware moves. It is to establish a reliable, measurable, and extensible robotic architecture that can support increasingly advanced manipulation and mobility capabilities.**