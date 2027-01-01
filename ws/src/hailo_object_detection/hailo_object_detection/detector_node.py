from time import perf_counter_ns

import cv2
import rclpy
import yaml
from cv_bridge import CvBridge
from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus, KeyValue
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from sensor_msgs.msg import Image
from vision_msgs.msg import Detection2D, Detection2DArray, ObjectHypothesisWithPose

from hailo_object_detection import CPU_DEVICE
from hailo_object_detection.inference import DetectorInference
from hailo_object_detection.metrics import Metrics
from hailo_object_detection.model_config import CONFIG, load_profile
from picarx_interfaces.nodes import DETECTION_NODE
from picarx_interfaces.topics import ANNOTATED_IMAGE, CAMERA_IMAGE_RAW, DETECTIONS, DETECTION_METRICS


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
        self.inference_device = self.options["inference_device"]
        profile = load_profile(
            self.options["registry"], self.model, inference_device=self.inference_device
        )
        self.run_info = {"model": self.model, "inference_device": self.inference_device}
        cpu_options = {}
        if self.inference_device == CPU_DEVICE:
            cpu_options = {
                key: self.options[key] for key in ("cpu_intra_op_threads", "cpu_inter_op_threads")
            }
            self.run_info.update(cpu_options)
        self.bridge = CvBridge()
        self.publisher = self.create_publisher(Detection2DArray, DETECTIONS, 10)
        self.images = None
        if self.options["publish_annotated_image"]:
            self.images = self.create_publisher(Image, ANNOTATED_IMAGE, 1)
        self.diagnostics = None
        if self.options["publish_metrics"]:
            self.diagnostics = self.create_publisher(DiagnosticArray, DETECTION_METRICS, 10)
        interval = self.options["metrics_interval_sec"]
        if interval <= 0:
            raise ValueError("metrics_interval_sec must be positive")
        self.create_subscription(Image, CAMERA_IMAGE_RAW, self.image_callback, 1)
        self.engine = DetectorInference(
            profile, self.options["confidence_threshold"], inference_device=self.inference_device,
            **cpu_options,
        )
        try:
            self.metrics = Metrics()
            if self.diagnostics or self.options["log_metrics"]:
                self.create_timer(interval, self.report)
            details = {
                **self.run_info,
                "backend": profile["backend"],
                "input_shape": self.engine.input_shape,
            }
            startup = " ".join(f"{key}={value}" for key, value in details.items())
            self.get_logger().info(f"Ready: {startup}")
        except BaseException:
            self.destroy_node()
            raise

    def image_callback(self, msg):
        start = perf_counter_ns()
        self.metrics.received += 1
        try:
            rgb = self.bridge.imgmsg_to_cv2(msg, desired_encoding="rgb8")
            converted = perf_counter_ns()
            detections, times = self.engine.process(rgb)
            ready = perf_counter_ns()
            self.publisher.publish(detection_message(msg.header, detections))
            done = perf_counter_ns()
        except Exception as exc:
            self.metrics.failed += 1
            self.get_logger().error(f"Frame failed: {exc}", throttle_duration_sec=2.0)
            return
        times.update(conversion_ms=(converted - start) / 1e6,
                     message_publish_ms=(done - ready) / 1e6,
                     processing_ms=(done - start) / 1e6)
        self.metrics.record(times, len(detections))
        draw = self.images and self.images.get_subscription_count()
        if draw:
            annotated = rgb.copy()
        if draw or self.options["log_detections"]:
            for item in detections:
                label = f"{self.engine.labels[item.class_id]} {item.confidence:.1%}"
                x1, y1, x2, y2 = map(int, item.box)
                if self.options["log_detections"]:
                    self.get_logger().info(f"{label} box=({x1},{y1},{x2},{y2})")
                if draw:
                    cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 255, 0), 2)
                    cv2.putText(annotated, label, (x1, max(16, y1 - 4)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
        if draw:
            image = self.bridge.cv2_to_imgmsg(annotated, encoding="rgb8")
            image.header = msg.header
            self.images.publish(image)

    def report(self):
        values = {**self.run_info, **self.metrics.sample()}
        if self.diagnostics:
            hardware_id = "CPU" if self.inference_device == CPU_DEVICE else "HAILO8"
            status = DiagnosticStatus(name=DETECTION_NODE, hardware_id=hardware_id)
            status.values = [KeyValue(key=k, value=str(v)) for k, v in values.items()]
            msg = DiagnosticArray(status=[status])
            msg.header.stamp = self.get_clock().now().to_msg()
            self.diagnostics.publish(msg)
        if self.options["log_metrics"]:
            self.get_logger().info(" ".join(f"{k}={v}" for k, v in values.items()))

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
