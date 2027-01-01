# Makefile for PiCar-X ROS2 Jazzy MVP
# Per-node sections with build / run / stop / clean targets

# Anchor every path to this Makefile so targets work from any directory
ROOT    := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
WS_DIR  := $(ROOT)/ws
SRC_DIR := $(WS_DIR)/src

SHELL   := /bin/bash
# Consumed by mvp_launch.py to resolve vocabulary/calibration/bag paths
export PICARX_ROOT := $(ROOT)

# Common ROS 2 environment for all run/stop commands
SETUP   := source $(HOME)/ros2_jazzy/install/setup.bash && source $(WS_DIR)/install/setup.bash

# ORB-SLAM3 assets
VOCAB   := $(SRC_DIR)/orb_slam3_ros2_mono_publisher/vocabulary/ORBvoc.txt
CFG     := $(SRC_DIR)/orb_slam3_ros2_mono_publisher/config/monocular/calib.yaml

# PID files so we can stop nodes started via make
PID_DIR        := $(ROOT)/.pids
CAMERA_PID     := $(PID_DIR)/camera.pid
MOTOR_PID      := $(PID_DIR)/motor.pid
TELEOP_PID     := $(PID_DIR)/teleop.pid
SLAM_PID       := $(PID_DIR)/slam.pid
DETECTION_PID  := $(PID_DIR)/detection.pid

.PHONY: \
	all all.build all.run all.stop all.clean \
	camera.build camera.run camera.stop camera.clean \
	motor.build motor.run motor.stop motor.clean \
	teleop.build teleop.run teleop.stop teleop.clean \
	slam.build slam.run slam.stop slam.clean \
	detection.build detection.run detection.stop detection.clean \
	recorder.run recorder.stop

###############################################################################
# TOP-LEVEL (ALL) SECTION
###############################################################################

all: all.build

# Single colcon build for all relevant packages (one liner, as before)
all.build:
	@echo "[ALL] Building full workspace (interfaces + nodes + bringup + teleop + SLAM)..."
	cd $(WS_DIR) && \
		source $(HOME)/ros2_jazzy/install/setup.bash && \
		colcon build --symlink-install \
			--packages-select picarx_interfaces picarx_camera picarx_motor \
			                  picarx_bringup hailo_object_detection \
				                  teleop_twist_keyboard orbslam3_pose

# Use the bringup launch as the "all.run"
all.run:
	@echo "[ALL] Launching full MVP via picarx_bringup/mvp_launch.py..."
	cd $(ROOT) && $(SHELL) -c "$(SETUP) && ros2 launch picarx_bringup mvp_launch.py $(DETECTOR_INFERENCE_ARGS)"

all.stop:
	@echo "[ALL] Stopping individual nodes started via make (best effort)..."
	$(MAKE) camera.stop
	$(MAKE) motor.stop
	$(MAKE) teleop.stop
	$(MAKE) slam.stop
	$(MAKE) detection.stop

all.clean:
	@echo "[ALL] Cleaning workspace build/install/log and PID files..."
	cd $(WS_DIR) && rm -rf build install log
	@rm -rf $(PID_DIR)

###############################################################################
# CAMERA SECTION
###############################################################################

camera.build:
	@echo "[CAMERA] Building picarx_camera..."
	cd $(WS_DIR) && \
		source $(HOME)/ros2_jazzy/install/setup.bash && \
		colcon build --symlink-install --packages-select picarx_camera

camera.run:
	@echo "[CAMERA] Starting picarx_camera_node..."
	@mkdir -p $(PID_DIR)
	@$(SHELL) -c '$(SETUP) && exec env --default-signal=INT ros2 run picarx_camera camera_node --ros-args $(if $(WIDTH),-p width:=$(WIDTH)) $(if $(HEIGHT),-p height:=$(HEIGHT))' & echo $$! > $(CAMERA_PID)
	@echo "[CAMERA] PID stored in $(CAMERA_PID)"

camera.stop:
	@echo "[CAMERA] Stopping picarx_camera_node (if running)..."
	@if [ -s $(CAMERA_PID) ]; then \
		PID=$$(cat $(CAMERA_PID)); \
		echo "[CAMERA] Killing PID $$PID and its node process"; \
		pkill -INT -P $$PID 2>/dev/null || true; \
		kill -INT $$PID 2>/dev/null || true; \
		rm -f $(CAMERA_PID); \
	else \
		echo "[CAMERA] No PID file, nothing to stop."; \
	fi

camera.clean:
	@echo "[CAMERA] Cleaning picarx_camera from build/install..."
	cd $(WS_DIR) && rm -rf build/picarx_camera install/picarx_camera

###############################################################################
# MOTOR SECTION
###############################################################################

motor.build:
	@echo "[MOTOR] Building picarx_motor..."
	cd $(WS_DIR) && \
		source $(HOME)/ros2_jazzy/install/setup.bash && \
		colcon build --symlink-install --packages-select picarx_motor

motor.run:
	@echo "[MOTOR] Starting picarx_motor_node..."
	@mkdir -p $(PID_DIR)
	@$(SHELL) -c '$(SETUP) && exec ros2 run picarx_motor motor_controller_node' & echo $$! > $(MOTOR_PID)
	@echo "[MOTOR] PID stored in $(MOTOR_PID)"

motor.stop:
	@echo "[MOTOR] Stopping picarx_motor_node (if running)..."
	@if [ -s $(MOTOR_PID) ]; then \
		PID=$$(cat $(MOTOR_PID)); \
		echo "[MOTOR] Killing PID $$PID and its node process"; \
		pkill -INT -P $$PID 2>/dev/null || true; \
		kill -INT $$PID 2>/dev/null || true; \
		rm -f $(MOTOR_PID); \
	else \
		echo "[MOTOR] No PID file, nothing to stop."; \
	fi

motor.clean:
	@echo "[MOTOR] Cleaning picarx_motor from build/install..."
	cd $(WS_DIR) && rm -rf build/picarx_motor install/picarx_motor

###############################################################################
# TELEOP SECTION
###############################################################################

teleop.build:
	@echo "[TELEOP] Building teleop_twist_keyboard..."
	cd $(WS_DIR) && \
		source $(HOME)/ros2_jazzy/install/setup.bash && \
		colcon build --symlink-install --packages-select teleop_twist_keyboard

teleop.run:
	@echo "[TELEOP] Starting teleop_twist_keyboard in the current terminal..."
	@echo "[TELEOP] Use this terminal to send key commands; CTRL-C to quit."
	cd $(ROOT) && $(SHELL) -c "$(SETUP) && python3 $(SRC_DIR)/picarx_bringup/picarx_bringup/scripts/run_teleop.py"

# teleop.stop is mostly symbolic, because teleop.run blocks until CTRL-C
teleop.stop:
	@echo "[TELEOP] No background teleop process to stop; exit the teleop terminal with CTRL-C."

teleop.clean:
	@echo "[TELEOP] Cleaning teleop_twist_keyboard from build/install..."
	cd $(WS_DIR) && rm -rf build/teleop_twist_keyboard install/teleop_twist_keyboard

###############################################################################
# SLAM SECTION (orbslam3_pose wrapper node)
###############################################################################

slam.build:
	@echo "[SLAM] Building orbslam3_pose..."
	cd $(WS_DIR) && \
		source $(HOME)/ros2_jazzy/install/setup.bash && \
		colcon build --symlink-install --packages-select orbslam3_pose

slam.run:
	@echo "[SLAM] Starting ORB-SLAM3 mono node..."
	@mkdir -p $(PID_DIR)
	@$(SHELL) -c 'cd $(ROOT) && $(SETUP) && exec ros2 run orbslam3_pose mono $(VOCAB) $(CFG)' & echo $$! > $(SLAM_PID)
	@echo "[SLAM] PID stored in $(SLAM_PID)"

slam.stop:
	@echo "[SLAM] Stopping ORB-SLAM3 mono node (if running)..."
	@if [ -s $(SLAM_PID) ]; then \
		PID=$$(cat $(SLAM_PID)); \
		echo "[SLAM] Killing PID $$PID and its node process"; \
		pkill -INT -P $$PID 2>/dev/null || true; \
		kill -INT $$PID 2>/dev/null || true; \
		rm -f $(SLAM_PID); \
	else \
		echo "[SLAM] No PID file, nothing to stop."; \
	fi

slam.clean:
	@echo "[SLAM] Cleaning orbslam3_pose from build/install..."
	cd $(WS_DIR) && rm -rf build/orbslam3_pose install/orbslam3_pose

###############################################################################
# RECORDER (optional manual control)
###############################################################################

recorder.run:
	@echo "[RECORDER] Recording topics to rosbag2 (camera + cmd_vel)..."
	cd $(ROOT) && mkdir -p bags && $(SHELL) -c "$(SETUP) && python3 $(SRC_DIR)/picarx_bringup/picarx_bringup/scripts/run_recorder.py"

recorder.stop:
	@echo "[RECORDER] Stop the recorder with Ctrl-C in the recorder terminal."

###############################################################################
# OBJECT DETECTION
#################################################################################

detection.build:
	@echo "[HAILO] Building hailo_object_detection..."
	cd $(WS_DIR) && \
		source $(HOME)/ros2_jazzy/install/setup.bash && \
		colcon build --symlink-install --packages-up-to hailo_object_detection

DETECTOR_INFERENCE_ARGS = $(if $(MODEL),model:=$(MODEL)) \
	$(if $(INFERENCE_DEVICE),inference_device:=$(INFERENCE_DEVICE)) \
	$(if $(CPU_INTRA_OP_THREADS),cpu_intra_op_threads:=$(CPU_INTRA_OP_THREADS)) \
	$(if $(CPU_INTER_OP_THREADS),cpu_inter_op_threads:=$(CPU_INTER_OP_THREADS))
DETECTION_ARGS = $(DETECTOR_INFERENCE_ARGS) $(if $(ANNOTATE),publish_annotated_image:=$(ANNOTATE)) $(if $(LOG_DETECTIONS),log_detections:=$(LOG_DETECTIONS))

detection.run:
	@echo "[DETECTION] Starting object detection node..."
	@mkdir -p $(PID_DIR)
	@if [ -s $(DETECTION_PID) ] && kill -0 "$$(cat $(DETECTION_PID))" 2>/dev/null; then echo "Detector already running"; exit 1; fi
	@$(SHELL) -c '$(SETUP) && exec env --default-signal=INT ros2 launch hailo_object_detection detection.launch.py $(DETECTION_ARGS)' & echo $$! > $(DETECTION_PID)
	@echo "[DETECTION] PID stored in $(DETECTION_PID)"

detection.stop:
	@echo "[DETECTION] Stopping object detection node (if running)..."
	@if [ -s $(DETECTION_PID) ]; then \
		PID=$$(cat $(DETECTION_PID)); \
		echo "[DETECTION] Killing PID $$PID and its node process"; \
		kill -INT $$PID 2>/dev/null || true; \
		for i in {1..60}; do ps -p $$PID -o stat= | grep -q '^[^Z]' || break; sleep 0.1; done; \
		if ps -p $$PID -o stat= | grep -q '^[^Z]'; then echo "Detector still running"; exit 1; fi; \
		rm -f $(DETECTION_PID); \
	else \
		echo "[HAILO] No PID file, nothing to stop."; \
	fi

detection.clean:
	@echo "[HAILO] Cleaning hailo_object_detection from build/install..."
	cd $(WS_DIR) && rm -rf build/hailo_object_detection install/hailo_object_detection
