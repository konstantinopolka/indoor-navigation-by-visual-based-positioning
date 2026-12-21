# PiCar-X ROS2 Jazzy (Camera + Motors + Teleop + Recording)

The goal is to:

- Stream images from the PiCar-X CSI camera into ROS 2
- Visualize the images in RViz2 on your laptop
- Drive the robot with the keyboard (teleop)
- Record everything into rosbag2 for later SLAM experiments


## 1. System dependencies on Debian 13 + ROS 2 Jazzy

The Pi workflow uses a source build of ROS 2 Jazzy under `~/ros2_jazzy`. Build it with `cv_bridge`, rosbag2 and a storage plugin (such as MCAP), and make `teleop_twist_keyboard` available through the workspace submodule.

### 1.1. Camera stack: Picamera2 and dependencies

Picamera2 depends on `libcamera`, `kms++/kmsxx`, and Python bindings. On Raspberry Pi OS this is pre-packaged, but on Debian 13 you may need to install or build some pieces.

Try first with packages:

```bash
sudo apt install -y   python3-pip   python3-opencv   python3-pyqt5   python3-libcamera   libcamera-apps   v4l-utils

# Picamera2 via pip (works on Raspberry Pi images; if it fails, use the manual install docs)
sudo pip3 install --break-system-packages picamera2
```

If Picamera2 cannot be installed from packages on your image, follow the official Picamera2 documentation for Debian using the PDF in your repo and the Raspberry Pi documentation.

### 1.2. Robot HAT / PiCar-X Python libraries

Assuming you already cloned the SunFounder libraries into your home directory:

```bash
cd ~
# If not already present
# git clone https://github.com/sunfounder/robot-hat.git
# git clone https://github.com/sunfounder/picar-x.git

sudo pip3 install --break-system-packages   smbus2   adafruit-pca9685   rpi-ws281x   gpiozero   lgpio

sudo apt install -y i2c-tools python3-gpiozero python3-lgpio
```

Make sure I2C is enabled and the Robot HAT MCU is visible at address `0x14`:

```bash
sudo i2cdetect -y 1
```

You should see `14` in the scan table.

## 2. Environment setup on the Pi

The Makefile sources ROS 2 and the workspace overlay for you. For direct `ros2` commands, source the matching setup files from the repository root after building:

```bash
source ~/ros2_jazzy/install/setup.bash
source ws/install/setup.bash
```

Use `setup.zsh` instead in Zsh.

## 3. Node behaviour and PiCar-X functionality

### 3.1. `picarx_camera` package

**Node name:** `picarx_camera_node`

**Main responsibilities:**

- Initialize the PiCar-X CSI camera via Picamera2.
- Capture frames continuously in a video configuration (not single still images).
- Convert the raw numpy array frames to ROS 2 `sensor_msgs/msg/Image` messages using `cv_bridge`.
- Publish:
  - `/camera/image_raw` (type `sensor_msgs/msg/Image`),
  - `/camera/camera_info` (type `sensor_msgs/msg/CameraInfo`).

**How it uses PiCar-X hardware:**

- Talks to the CSI camera module connected to the Raspberry Pi's camera connector.
- Uses Picamera2 and the underlying `libcamera` pipeline to stream images.

Downstream components (SLAM, object detection, etc.) will subscribe to `/camera/image_raw`.

### 3.2. `picarx_motor` package

**Node name:** `picarx_motor_node`

**Main responsibilities:**

- Initialize the `Picarx` class from the SunFounder library, which internally communicates with the Robot HAT MCU over I2C.
- Subscribe to `/cmd_vel` (type `geometry_msgs/msg/Twist`).
- Interpret `linear.x` (forward/backward speed) and `angular.z` (turn rate) from incoming `Twist` messages.
- Map these values to:
  - DC motor speed (PWM values) for forward/backward motion.
  - Servo steering angle for left/right turning.

**How it uses PiCar-X hardware:**

- `Picarx` uses the Robot HAT to
  - generate PWM signals for the drive motors,
  - control the steering servo motor,
  - handle power and possibly LEDs.
- This happens over I2C at address `0x14`.

With this node running, any other ROS 2 node that publishes `cmd_vel` can drive the robot (e.g., `teleop_twist_keyboard`, a SLAM-based navigation node, etc.).

## 4. Makefile: one command to build and run

The `Makefile` in the project root wraps the whole workflow. Every path is anchored to the Makefile itself, so the targets work from any directory; the launch file resolves the vocabulary, calibration and `bags/` paths through the exported `PICARX_ROOT`.

### 4.1. Build

```bash
make all.build        # build every package in one colcon invocation
make camera.build     # or build one package at a time
make motor.build
make detection.build
make slam.build
make teleop.build
```

### 4.2. Run

```bash
make all.run          # full MVP via picarx_bringup/mvp_launch.py
make camera.run       # single node in the background (PID in .pids/)
make motor.run
make detection.run
make slam.run
make teleop.run       # foreground keyboard teleop
make recorder.run     # foreground rosbag2 recorder
```

`make all.run` starts camera, motor, Hailo detection, ORB-SLAM3 mono and the bag recorder. To skip recording while testing (raw image bags grow at tens of MB/s):

```bash
ros2 launch picarx_bringup mvp_launch.py start_recorder:=false
```

The camera defaults to 640×480. To run it at 800×600, use
`make camera.run WIDTH=800 HEIGHT=600`.

For YOLO11s and YOLO26s profile selection, HailoRT requirements, and detector
topics, see the [detector README](ws/src/hailo_object_detection/README.md).

### 4.3. Stop and clean

```bash
make camera.stop      # stop a node started via make *.run
make all.stop         # stop every node started via make

make all.clean        # wipe ws/build, ws/install, ws/log and .pids
```

`make all.clean` is the target to use after moving the repository: `--symlink-install` bakes absolute paths into `ws/install`, so a relocated workspace must be rebuilt from clean.

Stop foreground commands (`all.run`, `teleop.run`, and `recorder.run`) with `Ctrl+C`.

## 5. Launching RViz2 on your laptop

On your laptop (with ROS 2 Jazzy installed), you can visualize the camera stream.

1. Install desktop ROS 2 with RViz2:

   ```bash
   sudo apt install ros-jazzy-desktop
   ```

2. Make sure your laptop and the Pi are on the same network and use the same `ROS_DOMAIN_ID` (default is `0`).

3. On the laptop:

   ```bash
   source /opt/ros/jazzy/setup.bash
   rviz2
   ```

4. In RViz2:
   - Add an `Image` display.
   - Set the topic to `/camera/image_raw`.

You should now see the live image stream while you drive the robot with the keyboard.
