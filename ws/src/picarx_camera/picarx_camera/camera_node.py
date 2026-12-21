#!/usr/bin/env python3
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import Image, CameraInfo
from cv_bridge import CvBridge
from picamera2 import Picamera2
import numpy as np

from picarx_interfaces.topics import (
    CAMERA_IMAGE_RAW, CAMERA_INFO
)

VERTICAL_RESOLUTION = 480
HORIZONTAL_RESOLUTION = 640
FPS = 30

class PiCarXCameraNode(Node):
    def __init__(self):
        super().__init__('picarx_camera_node')
        self.width = self.declare_parameter('width', HORIZONTAL_RESOLUTION).value
        self.height = self.declare_parameter('height', VERTICAL_RESOLUTION).value

        # Publishers
        self.image_pub = self.create_publisher(Image, CAMERA_IMAGE_RAW, 10)
        self.info_pub = self.create_publisher(CameraInfo, CAMERA_INFO, 10)

        # CV Bridge (OpenCV <-> ROS Image converter)
        self.bridge = CvBridge()

        # Use video configuration — optimized for continuous streaming (not still shots)
        # Picamera2 Setup
        self.camera = Picamera2()
        config = self.camera.create_video_configuration(
            # Picamera2's packed BGR888 exposes RGB bytes on little-endian Pi.
            main={"size": (self.width, self.height), "format": "BGR888"},
            controls={"FrameRate": float(FPS)},
        )
        self.camera.configure(config)
        self.camera.start()

        # Timer: ~30 FPS
        self.timer = self.create_timer(1.0 / FPS, self.publish_frame)

        self.get_logger().info('Camera node started')

    def publish_frame(self):
        # Capture frame
        frame = self.camera.capture_array()

        # Convert to ROS Image message
        msg = self.bridge.cv2_to_imgmsg(frame, encoding='rgb8')
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = 'camera_link'

        # Publish image
        self.image_pub.publish(msg)

        # Camera Info (simplified, add calibration later)
        info_msg = CameraInfo()
        info_msg.header = msg.header
        info_msg.height = msg.height
        info_msg.width = msg.width
        self.info_pub.publish(info_msg)

    def destroy_node(self):
        self.camera.stop()
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = PiCarXCameraNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
