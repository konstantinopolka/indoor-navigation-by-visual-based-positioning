import pytest
import yaml

from hailo_object_detection.model_config import load_profile


@pytest.fixture
def registry(tmp_path):
    profile = {
        "backend": "onnx",
        "hef": "missing.hef",
        "neural_onnx": "neural.onnx",
        "onnx": "post.onnx",
        "onnx_config": "config.json",
        "labels": "labels.txt",
    }
    for key in ("neural_onnx", "onnx", "onnx_config"):
        (tmp_path / profile[key]).touch()
    (tmp_path / profile["labels"]).write_text("person\n")

    def write(**overrides):
        preset = {**profile, **overrides}
        path = tmp_path / "models.yaml"
        path.write_text(yaml.safe_dump({"models": {"test_profile": preset}}))
        return path

    return write


def test_cpu_profile_requires_only_onnx_artifacts(registry):
    path = registry()

    profile = load_profile(path, "test_profile", inference_device="cpu")

    assert profile["neural_onnx"] == str(path.parent / "neural.onnx")
    assert profile["onnx"] == str(path.parent / "post.onnx")
    assert profile["onnx_config"] == str(path.parent / "config.json")
    assert profile["labels"] == ["person"]
    with pytest.raises(FileNotFoundError, match="missing hef"):
        load_profile(path, "test_profile")


@pytest.mark.parametrize("neural_onnx", [None, "missing.onnx"])
def test_default_hailo_profile_ignores_neural_onnx(registry, neural_onnx):
    path = registry(hef="present.hef", neural_onnx=neural_onnx)
    hef = path.parent / "present.hef"
    hef.touch()

    assert load_profile(path, "test_profile")["hef"] == str(hef)


@pytest.mark.parametrize(
    "device, overrides, match",
    [
        ("gpu", {}, "inference_device.*gpu"),
        ("cpu", {"backend": "hailo_nms"}, "test_profile.*cpu"),
        ("cpu", {"backend": "damoyolo"}, "test_profile.*cpu"),
        ("cpu", {"neural_onnx": None}, "test_profile.*cpu"),
    ],
)
def test_unsupported_device_combinations(registry, device, overrides, match):
    with pytest.raises(ValueError, match=match):
        load_profile(registry(**overrides), "test_profile", inference_device=device)


def test_cpu_reports_missing_neural_artifact(registry):
    with pytest.raises(FileNotFoundError, match="missing neural_onnx"):
        load_profile(registry(neural_onnx="absent.onnx"), "test_profile", inference_device="cpu")
