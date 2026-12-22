import builtins
import importlib
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest


@pytest.fixture
def split_model(monkeypatch, tmp_path):
    config = Path(__file__).resolve().parents[1] / "config/onnx/config_onnx_yolo26s.json"
    mapping = json.loads(config.read_text())["output_tensor_mapping"]
    heads = {
        name: np.zeros((1, *chw), dtype=np.float32) for name, chw in mapping.values()
    }
    heads[next(name for name, value in heads.items() if value.shape == (1, 80, 80, 80))][
        0, 1, 2, 3
    ] = 7
    outputs = [
        SimpleNamespace(name=name, shape=list(tensor.shape), type="tensor(float)")
        for name, tensor in reversed(list(heads.items()))
    ]
    image = SimpleNamespace(name="images", shape=[1, 3, 640, 640], type="tensor(float)")
    calls = SimpleNamespace(feeds=[], options=[], image=image, outputs=outputs,
                            post_inputs=outputs.copy())

    def neural_run(names, feed):
        calls.feeds.append(feed)
        return [heads[name] for name in names]

    def decode_run(names, feed):
        assert set(feed) == set(heads)
        for name in heads:
            assert feed[name] is heads[name]
        return [np.array([[[80, 240, 560, 400, 0.75, 0]]], dtype=np.float32)]

    def session(path, options, *, providers):
        assert providers == ["CPUExecutionProvider"]
        if path == "neural.onnx":
            calls.options.append(options)
            return SimpleNamespace(get_inputs=lambda: [image], get_outputs=lambda: outputs,
                                   run=neural_run)
        assert path == "post.onnx"
        result = SimpleNamespace(shape=[1, 300, 6])
        return SimpleNamespace(get_inputs=lambda: calls.post_inputs,
                               get_outputs=lambda: [result], run=decode_run)

    monkeypatch.setitem(sys.modules, "onnxruntime", SimpleNamespace(
        SessionOptions=SimpleNamespace, InferenceSession=session,
        ExecutionMode=SimpleNamespace(ORT_SEQUENTIAL=0, ORT_PARALLEL=1),
    ))
    profile = {
        "backend": "onnx", "hef": str(tmp_path / "missing.hef"),
        "onnx": "post.onnx", "neural_onnx": "neural.onnx",
        "onnx_config": str(config), "labels": ["person"] * 80,
    }
    return profile, calls


def test_engine_import_does_not_load_hailort_in_a_fresh_interpreter():
    subprocess.run(
        [sys.executable, "-c",
         "import sys; sys.modules['hailo_platform'] = None; "
         "import hailo_object_detection.inference"],
        check=True,
    )


@pytest.mark.parametrize("threads, execution_mode", [((1, 1), 0), ((2, 2), 1)])
def test_cpu_engine_normalizes_rgb_and_restores_detections_without_hailo(
    monkeypatch, split_model, threads, execution_mode
):
    original_import = builtins.__import__

    def without_hailo(name, *args, **kwargs):
        if name == "hailo_platform":
            pytest.fail("CPU mode tried to import HailoRT")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", without_hailo)
    engine_type = importlib.import_module("hailo_object_detection.inference").DetectorInference
    profile, calls = split_model
    engine = engine_type(
        profile, 0.5, inference_device="cpu",
        cpu_intra_op_threads=threads[0], cpu_inter_op_threads=threads[1],
    )
    rgb = np.full((2, 4, 3), [0, 127, 255], dtype=np.uint8)
    try:
        detections, times = engine.process(rgb)
    finally:
        engine.close()

    tensor = calls.feeds[0]["images"]
    assert tensor.dtype == np.float32
    assert tensor.shape == (1, 3, 640, 640)
    assert tensor.flags.c_contiguous
    np.testing.assert_allclose(tensor[0, :, 200, 300], [0, 127 / 255, 1])
    np.testing.assert_allclose(tensor[0, :, 0, 300], 114 / 255)
    detection, = detections
    assert (detection.class_id, detection.confidence, detection.box) == (
        0, 0.75, (0.5, 0.5, 3.5, 1.5)
    )
    assert set(times) == {"preprocess_ms", "inference_ms", "postprocess_ms"}
    assert all(value >= 0 for value in times.values())
    options, = calls.options
    assert (options.intra_op_num_threads, options.inter_op_num_threads) == threads
    assert options.execution_mode == execution_mode


@pytest.mark.parametrize("dtype, shape", [
    ("tensor(uint8)", [1, 3, 640, 640]), ("tensor(float)", [1, 640, 640, 3]),
])
def test_cpu_rejects_an_incompatible_input(split_model, dtype, shape):
    from hailo_object_detection.cpu_inference import CpuRunner

    profile, calls = split_model
    calls.image.type, calls.image.shape = dtype, shape
    with pytest.raises(ValueError, match="input.*float32"):
        CpuRunner(profile["neural_onnx"], intra_op_threads=1, inter_op_threads=1)


@pytest.mark.parametrize("intra, inter", [(0, 1), (1, -1), (1.5, 1), (1, True)])
def test_cpu_rejects_invalid_threads(intra, inter):
    from hailo_object_detection.cpu_inference import CpuRunner

    with pytest.raises(ValueError, match="positive integer"):
        CpuRunner("missing.onnx", intra_op_threads=intra, inter_op_threads=inter)


@pytest.mark.parametrize("error", ["missing", "extra", "shape", "dtype", "post_shape"])
def test_cpu_rejects_incompatible_heads(split_model, error):
    from hailo_object_detection.inference import DetectorInference

    profile, calls = split_model
    head = calls.outputs[0]
    if error == "missing":
        calls.outputs.pop()
    elif error == "extra":
        calls.outputs.append(SimpleNamespace(name="wrong", shape=head.shape, type=head.type))
    elif error == "shape":
        calls.outputs[0] = SimpleNamespace(name=head.name, shape=[1, 80, 8, 8], type=head.type)
    elif error == "dtype":
        calls.outputs[0] = SimpleNamespace(name=head.name, shape=head.shape, type="tensor(uint8)")
    else:
        calls.post_inputs[0] = SimpleNamespace(name=head.name, shape=[1, 80, 8, 8], type=head.type)
    with pytest.raises(ValueError, match="ONNX tensor"):
        DetectorInference(profile, 0.5, inference_device="cpu")


def test_cpu_rejects_matching_but_incomplete_split(split_model, tmp_path):
    from hailo_object_detection.inference import DetectorInference

    profile, calls = split_model
    config = json.loads(Path(profile["onnx_config"]).read_text())
    mapping = config["output_tensor_mapping"]
    omitted_name, _ = mapping.pop(next(iter(mapping)))
    calls.outputs[:] = [head for head in calls.outputs if head.name != omitted_name]
    calls.post_inputs[:] = calls.outputs
    path = tmp_path / "incomplete.json"
    path.write_text(json.dumps(config))
    with pytest.raises(ValueError, match="requires 6 ONNX tensor outputs"):
        DetectorInference({**profile, "onnx_config": str(path)}, 0.5, inference_device="cpu")


def test_hailo_runner_closes_if_decoder_cannot_start(monkeypatch):
    from hailo_object_detection import hailo_inference
    from hailo_object_detection.inference import DetectorInference

    closed = []
    runner = SimpleNamespace(input_shape=(640, 640, 3), outputs=[],
                             close=lambda: closed.append(True))
    monkeypatch.setattr(hailo_inference, "HailoRunner", lambda _: runner)
    with pytest.raises(ValueError):
        DetectorInference({"hef": "unused.hef", "backend": "hailo_nms", "labels": ["person"]}, 0.5)
    assert closed == [True]
