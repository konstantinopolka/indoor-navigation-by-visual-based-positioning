from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, Shutdown
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
import yaml

from hailo_object_detection.model_config import CONFIG
from picarx_interfaces.nodes import DETECTION_NODE


def generate_launch_description():
    defaults = yaml.safe_load((CONFIG / "detector.yaml").read_text())[DETECTION_NODE]["ros__parameters"]
    defaults["registry"] = str(CONFIG / "models.yaml")
    args = [DeclareLaunchArgument(k, default_value=str(v)) for k, v in defaults.items()]
    detector = Node(package="hailo_object_detection", executable="detector_node",
                    parameters=[{k: LaunchConfiguration(k) for k in defaults}],
                    output="screen", on_exit=Shutdown())
    return LaunchDescription([*args, detector])
