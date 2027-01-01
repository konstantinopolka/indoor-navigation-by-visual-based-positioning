from types import SimpleNamespace

import numpy as np

from hailo_object_detection.postprocessing.base import Detection, restore
from hailo_object_detection.postprocessing.hailo_nms import HailoNms
from hailo_object_detection.postprocessing.onnx_postprocessing import OnnxPostprocessor
from hailo_object_detection.preprocessing import Transform


def test_backends_agree():
    transform = Transform(640, 480, 0, 80, 1, 1)
    output = SimpleNamespace(name="nms", nms_shape=SimpleNamespace(number_of_classes=2))
    nms = HailoNms({"labels": ["a", "b"]}, (640, 640, 3), [output])
    rows = nms.decode({"nms": [[[], [[.25, .125, .75, .5, .8]]]]})
    expected = [Detection(1, .8, (80, 80, 320, 400))]
    assert restore(rows, transform, .5, 2) == expected

    def run(_, inputs):
        assert inputs["head"].shape == (1, 4, 10, 10)
        return [np.array([[[80, 160, 320, 480, .8, 1], [1, 90, 2, 99, .1, 0]]])]

    decoder = OnnxPostprocessor.__new__(OnnxPostprocessor)
    decoder.inference_device = "hailo"
    decoder.mapping = {"raw": ("head", [4, 10, 10])}
    decoder.session = SimpleNamespace(run=run)
    rows = decoder.decode({"raw": np.zeros((1, 10, 10, 4))})
    assert restore(rows, transform, .5, 2) == expected
    assert restore([], transform, .5, 2) == []
