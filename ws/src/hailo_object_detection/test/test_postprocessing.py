from types import SimpleNamespace

from hailo_object_detection.postprocessing.base import Detection, restore
from hailo_object_detection.postprocessing.hailo_nms import HailoNms
from hailo_object_detection.preprocessing import Transform


def test_hailo_nms_decoding():
    transform = Transform(640, 480, 0, 80, 1, 1)
    output = SimpleNamespace(name="nms", nms_shape=SimpleNamespace(number_of_classes=2))
    nms = HailoNms({"labels": ["a", "b"]}, (640, 640, 3), [output])
    rows = nms.decode({"nms": [[[], [[.25, .125, .75, .5, .8]]]]})
    expected = [Detection(1, .8, (80, 80, 320, 400))]
    assert restore(rows, transform, .5, 2) == expected

    assert restore([], transform, .5, 2) == []
