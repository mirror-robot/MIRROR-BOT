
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

# 3. Functional Requirements

## 3.1 SYS-01: Leader Arm Subsystem

### 3.1.1 Purpose

The leader arm is the human-operated input device. Its primary responsibility is to capture the angular position of its six mechanical joints and provide this information to the main computing system.

The leader arm shall remain passive and shall not perform autonomous movements.

### 3.1.2 Functional Requirements

|ID|Requirement|Priority|
|---|---|---|
|LDR-F-001|The leader arm shall support six independently measured mechanical joints.|Must|
|LDR-F-002|Each joint shall have an associated AS5600 magnetic encoder.|Must|
|LDR-F-003|The system shall acquire angular measurements from all six encoders.|Must|
|LDR-F-004|The ESP32 shall communicate with the six encoders through the TCA9548A I²C multiplexer.|Must|
|LDR-F-005|The ESP32 shall periodically acquire and update all six joint measurements.|Must|
|LDR-F-006|The system shall convert raw encoder readings into calibrated joint-angle values.|Must|
|LDR-F-007|The system shall support an individual zero/reference position for each joint.|Must|
|LDR-F-008|The system shall apply the required direction, offset, and scale calibration to each joint.|Must|
|LDR-F-009|The system shall detect invalid or unavailable encoder readings.|Must|
|LDR-F-010|The ESP32 shall transmit the six calibrated joint positions to the main computing system.|Must|
|LDR-F-011|The transmitted measurements shall include sufficient information to identify their validity and freshness.|Must|
|LDR-F-012|The leader subsystem shall not generate autonomous joint movements.|Must|

### 3.1.3 Expected Output

The leader subsystem shall provide a six-dimensional joint-state representation:

`[q1, q2, q3, q4, q5, q6]`

Each value represents the calibrated angular position of its corresponding mechanical joint.

The values shall be published through the system communication architecture as leader joint states.

### 3.1.4 Acceptance Criteria

The subsystem shall be considered functional when:

- All six encoders can be read independently.
    
- Moving one joint produces the corresponding joint-state change.
    
- Unmoved joints do not produce unintended large changes.
    
- Calibration offsets and direction corrections are applied correctly.
    
- Encoder communication failures can be detected.
    
- The measured positions are transmitted continuously while the system is operating.
    

---

## 3.6 SYS-06: Communication Subsystem

### 3.6.1 Purpose

The communication subsystem shall provide structured data exchange between the Raspberry Pi and the three ESP32 controllers.

The system shall maintain a consistent high-level ROS-based communication architecture while allowing suitable local transports for each embedded controller.

### 3.6.2 Communication Architecture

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

### 3.6.3 Functional Requirements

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

### 3.6.4 Proposed ROS 2 Interfaces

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

# 5. System-Level Acceptance Tests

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

# 6. MVP Completion Definition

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

# 7. Engineering Baseline Statement

The MVP shall be developed as a modular robotic system with distributed low-level control and centralized high-level coordination.

The leader ESP32 shall acquire joint measurements. The follower ESP32 shall execute servo commands. The rover ESP32 shall manage motor control, encoder feedback, and IMU acquisition. The Raspberry Pi shall coordinate the system through ROS 2 and execute high-level logic and vision processing.

The system shall prioritize reliable subsystem operation, measurable feedback, safe actuator behavior, and well-defined interfaces before introducing advanced autonomy.

**The primary engineering objective of the MVP is not simply to demonstrate that the hardware moves. It is to establish a reliable, measurable, and extensible robotic architecture that can support increasingly advanced manipulation and mobility capabilities.**