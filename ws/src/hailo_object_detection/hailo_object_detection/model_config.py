from pathlib import Path

import yaml
from ament_index_python.packages import get_package_share_directory

from hailo_object_detection import CPU_DEVICE, HAILO_DEVICE
from hailo_object_detection.postprocessing import ONNX_BACKEND, SUPPORTED_BACKENDS

CONFIG = Path(get_package_share_directory("hailo_object_detection")) / "config"


def load_profile(registry, name, *, inference_device=HAILO_DEVICE):
    if inference_device not in (HAILO_DEVICE, CPU_DEVICE):
        raise ValueError(f"Unsupported inference_device: {inference_device}; choose hailo or cpu")
    path = Path(registry).expanduser().resolve()
    models = yaml.safe_load(path.read_text())["models"]
    if name not in models:
        raise ValueError(f"Unknown profile {name}; choose from {list(models)}")
    profile = models[name].copy()
    backend = profile["backend"]
    if backend not in SUPPORTED_BACKENDS:
        raise ValueError(f"Unsupported backend: {backend}")
    if inference_device == CPU_DEVICE:
        if backend != ONNX_BACKEND or not profile.get("neural_onnx"):
            raise ValueError(f"{name}: cpu requires an ONNX profile with neural_onnx")
        files = ["neural_onnx", "labels"]
    else:
        files = ["hef", "labels"]
    if backend == ONNX_BACKEND:
        files.extend(["onnx", "onnx_config"])
    for key in files:
        file = path.parent / Path(profile[key]).expanduser()
        if not file.is_file():
            raise FileNotFoundError(f"{name}: missing {key}: {file}")
        profile[key] = str(file)
    labels = Path(profile["labels"]).read_text().splitlines()
    if not labels or not all(label.strip() for label in labels):
        raise ValueError("Provide one nonempty label per class")
    profile["labels"] = labels
    return profile
