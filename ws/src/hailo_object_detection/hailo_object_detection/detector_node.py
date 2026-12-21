import rclpy
import yaml
from cv_bridge import CvBridge
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from sensor_msgs.msg import Image
from vision_msgs.msg import Detection2D, Detection2DArray, ObjectHypothesisWithPose

from hailo_object_detection.hailo_inference import HailoInference
from hailo_object_detection.model_config import CONFIG, load_profile
from picarx_interfaces.nodes import DETECTION_NODE
from picarx_interfaces.topics import CAMERA_IMAGE_RAW, DETECTIONS


def detection_message(header, detections):
    message = Detection2DArray(header=header)
    for item in detections:
        x1, y1, x2, y2 = item.box
        det = Detection2D(header=header)
        det.bbox.center.position.x = float((x1 + x2) / 2)
        det.bbox.center.position.y = float((y1 + y2) / 2)
        det.bbox.size_x = float(x2 - x1)
        det.bbox.size_y = float(y2 - y1)
        result = ObjectHypothesisWithPose()
        result.hypothesis.class_id = str(item.class_id)
        result.hypothesis.score = item.confidence
        det.results.append(result)
        message.detections.append(det)
    return message


class HailoObjectDetectionNode(Node):
    def __init__(self):
        super().__init__(DETECTION_NODE)
        defaults = yaml.safe_load((CONFIG / "detector.yaml").read_text())
        params = defaults[DETECTION_NODE]["ros__parameters"]
        params["registry"] = str(CONFIG / "models.yaml")
        self.options = {k: self.declare_parameter(k, v).value for k, v in params.items()}
        self.model = self.options["model"]
        profile = load_profile(self.options["registry"], self.model)
        self.bridge = CvBridge()
        self.publisher = self.create_publisher(Detection2DArray, DETECTIONS, 10)
        self.create_subscription(Image, CAMERA_IMAGE_RAW, self.image_callback, 1)
        self.engine = HailoInference(profile, self.options["confidence_threshold"])
        self.get_logger().info(f"Ready: {self.model}, {profile['backend']}, {self.engine.input_shape}")

    def image_callback(self, msg):
        try:
            rgb = self.bridge.imgmsg_to_cv2(msg, desired_encoding="rgb8")
            detections = self.engine.process(rgb)
            self.publisher.publish(detection_message(msg.header, detections))
        except Exception as exc:
            self.get_logger().error(f"Frame failed: {exc}", throttle_duration_sec=2.0)

    def destroy_node(self):
        self.engine.close()
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = None
    try:
        node = HailoObjectDetectionNode()
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if node is not None:
            node.destroy_node()
        rclpy.try_shutdown()
