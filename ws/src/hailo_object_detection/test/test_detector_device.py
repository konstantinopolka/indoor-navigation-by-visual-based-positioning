from types import SimpleNamespace

import pytest
import rclpy

from hailo_object_detection import detector_node


@pytest.mark.parametrize(
    "device, options, hardware_id",
    [("hailo", [], "HAILO8"),
     ("cpu", ["inference_device:=cpu", "cpu_intra_op_threads:=2", "cpu_inter_op_threads:=3"],
      "CPU")],
)
def test_node_reports_selected_device(monkeypatch, device, options, hardware_id):
    profile_devices = []
    engine_options = []
    logs = []
    messages = []
    closed = []

    def load_profile(registry, model, **kwargs):
        profile_devices.append(kwargs.get("inference_device"))
        return {"backend": "onnx"}

    def make_engine(profile, threshold, **kwargs):
        engine_options.append(kwargs)
        return SimpleNamespace(input_shape=(640, 640, 3), close=lambda: closed.append(True))

    monkeypatch.setattr(detector_node, "load_profile", load_profile)
    monkeypatch.setattr(detector_node, "HailoInference", make_engine, raising=False)
    monkeypatch.setattr(detector_node, "DetectorInference", make_engine, raising=False)
    monkeypatch.setattr(detector_node.HailoObjectDetectionNode, "get_logger",
                        lambda self: SimpleNamespace(info=logs.append))
    args = ["--ros-args", "-p", "model:=yolo26s_coco"]
    for option in options:
        args.extend(["-p", option])

    rclpy.init(args=args)
    try:
        node = detector_node.HailoObjectDetectionNode()
        try:
            node.diagnostics = SimpleNamespace(publish=messages.append)
            node.metrics.record({"inference_ms": 12.5}, 0)
            node.report()
        finally:
            node.destroy_node()
    finally:
        rclpy.try_shutdown()

    assert closed == [True]
    assert profile_devices == [device]
    assert engine_options[0]["inference_device"] == device
    status, = messages[0].status
    assert status.hardware_id == hardware_id
    values = {item.key: item.value for item in status.values}
    assert values["inference_device"] == device
    assert values["inference_ms"] == "12.5"
    assert values["processed"] == "1"
    assert "model=yolo26s_coco" in logs[0]
    assert "backend=onnx" in logs[0]
    assert f"inference_device={device}" in logs[0]
    for name, count in (("cpu_intra_op_threads", 2), ("cpu_inter_op_threads", 3)):
        if device == "cpu":
            assert engine_options[0][name] == count
            assert values[name] == str(count)
            assert f"{name}={count}" in logs[0]
        else:
            assert name not in values


def test_node_closes_engine_if_metrics_cannot_start(monkeypatch):
    closed = []

    def fail_metrics():
        raise RuntimeError("metrics failed")

    monkeypatch.setattr(detector_node, "load_profile", lambda *args, **kwargs: {"backend": "onnx"})
    monkeypatch.setattr(detector_node, "DetectorInference", lambda *args, **kwargs:
                        SimpleNamespace(close=lambda: closed.append(True)))
    monkeypatch.setattr(detector_node, "Metrics", fail_metrics)
    rclpy.init(args=[])
    try:
        with pytest.raises(RuntimeError, match="metrics failed"):
            detector_node.HailoObjectDetectionNode()
    finally:
        rclpy.try_shutdown()
    assert closed == [True]
