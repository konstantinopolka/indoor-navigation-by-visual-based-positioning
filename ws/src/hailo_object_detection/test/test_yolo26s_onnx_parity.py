import os
from pathlib import Path

import cv2
import numpy as np
import pytest
import yaml

from hailo_object_detection.inference import DetectorInference
from hailo_object_detection.model_config import CONFIG, load_profile
from hailo_object_detection.postprocessing.base import restore
from hailo_object_detection.preprocessing import preprocess


BOX_TOLERANCE = 0.001
SCORE_TOLERANCE = 0.00001


@pytest.fixture(scope="module")
def yolo26s_models(tmp_path_factory):
    model_dir = os.environ.get("YOLO26S_ONNX_DIR")
    image_dir = os.environ.get("YOLO26S_IMAGE_DIR")
    if model_dir is None and image_dir is None:
        pytest.skip("Set YOLO26S_ONNX_DIR and YOLO26S_IMAGE_DIR to run artifact parity")
    assert model_dir and image_dir, "Both YOLO26S_ONNX_DIR and YOLO26S_IMAGE_DIR are required"
    import onnxruntime as ort

    model_dir = Path(model_dir).expanduser()
    registry = yaml.safe_load((CONFIG / "models.yaml").read_text())
    preset = registry["models"]["yolo26s_coco"]
    preset["labels"] = str(CONFIG / preset["labels"])
    preset["onnx_config"] = str(CONFIG / preset["onnx_config"])
    preset["neural_onnx"] = str(model_dir.resolve() / "yolo26s_neural.onnx")
    preset["onnx"] = str(model_dir.resolve() / "yolo26s_postprocessing.onnx")
    path = tmp_path_factory.mktemp("onnx-parity") / "models.yaml"
    path.write_text(yaml.safe_dump(registry))
    profile = load_profile(path, "yolo26s_coco", inference_device="cpu")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    full = ort.InferenceSession(
        str(model_dir / "yolo26s.onnx"), options, providers=["CPUExecutionProvider"]
    )
    engine = DetectorInference(profile, 0.5, inference_device="cpu")
    try:
        yield full, engine, Path(image_dir).expanduser()
    finally:
        engine.close()


def match_rows(actual, expected):
    """Match one-to-one by class, score and nearest box, independent of row order."""
    assert actual.shape == expected.shape
    box_max = score_max = 0.0
    unpaired = np.ones(len(actual), dtype=bool)
    for row in expected:
        error = np.abs(actual - row)
        candidates = np.flatnonzero(
            unpaired & (actual[:, 5] == row[5]) & (error[:, 4] <= SCORE_TOLERANCE)
        )
        assert candidates.size, f"No unmatched row for class and score: {row}"
        box_errors = error[candidates, :4].max(axis=1)
        closest = candidates[box_errors.argmin()]
        assert error[closest, :4].max() <= BOX_TOLERANCE, f"No matching box: {row}"
        unpaired[closest] = False
        box_max = max(box_max, float(error[closest, :4].max()))
        score_max = max(score_max, float(error[closest, 4]))
    return box_max, score_max


@pytest.mark.parametrize("filename", ["room.png", "bus.jpg", "zidane.jpg"])
def test_split_yolo26s_matches_original_graph(yolo26s_models, filename):
    full, engine, image_dir = yolo26s_models
    bgr = cv2.imread(str(image_dir / filename))
    assert bgr is not None, f"Could not read {image_dir / filename}"
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    tensor, transform = preprocess(rgb, engine.input_shape)
    prepared = engine.runner.prepare(tensor)
    input_name = full.get_inputs()[0].name
    expected = full.run(None, {input_name: prepared})[0][0]
    actual = engine.decoder.decode(engine.runner.infer(prepared))
    assert expected.shape == (300, 6)
    box_error, score_error = match_rows(actual, expected)

    expected_detections = restore(expected, transform, 0.5, len(engine.labels))
    detections, _ = engine.process(rgb)
    actual_rows = np.array(
        [[*item.box, item.confidence, item.class_id] for item in detections]
    ).reshape(-1, 6)
    expected_rows = np.array(
        [[*item.box, item.confidence, item.class_id] for item in expected_detections]
    ).reshape(-1, 6)
    match_rows(actual_rows, expected_rows)
    print(f"{filename}: {len(actual)} rows, {len(detections)} detections; "
          f"max box error {box_error:.8g} px, max score error {score_error:.8g}")
