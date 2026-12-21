from types import SimpleNamespace

from hailo_object_detection.preprocessing import preprocess
import numpy as np
import pytest


def test_centered_black_with_fractional_inverse_padding():
    rgb = np.full((601, 800, 3), 255, np.uint8)
    tensor, transform = preprocess(
        rgb, (640, 640, 3), padding_color=0, use_nominal_geometry=True
    )
    assert tensor[0, 78, 0, 0] == 0
    assert tensor[0, 79, 0, 0] == 255
    assert transform.restore((80, 159.5, 400, 399.5)) == pytest.approx((100, 100, 500, 400))


@pytest.fixture
def heads():
    return {f"{size}_{channels}": np.zeros((1, size, size, channels), np.float32)
            for size in (20, 80, 40) for channels in (81, 68)}


def decoder(heads, iou=0.45):
    from hailo_object_detection.postprocessing.damoyolo import DamoYoloPostprocessor

    streams = [SimpleNamespace(name=k, shape=v.shape[1:]) for k, v in heads.items()]
    profile = {"labels": list(range(80)), "nms_iou_threshold": iou}
    return DamoYoloPostprocessor(profile, (640, 640, 3), streams, threshold=0.5)


def test_dfl_class_order_and_threshold(heads):
    heads["40_68"][0, 10, 12, [1, 19, 37, 55]] = 1000
    heads["40_81"][0, 10, 12, [0, 79, 80]] = [.49, .5, .99]
    rows = decoder(heads).decode(dict(reversed(heads.items())))
    np.testing.assert_allclose(rows, [[176, 128, 240, 224, .5, 79]])


def test_multilabel_and_class_aware_suppression(heads):
    assert len(decoder(heads).decode(heads)) == 0
    heads["80_81"][0, 20, 20, :2] = [.9, .8]
    heads["80_81"][0, 20, 21, 0] = .7
    rows = decoder(heads).decode(heads)
    np.testing.assert_allclose(rows, [[96, 96, 224, 224, .9, 0], [96, 96, 224, 224, .8, 1]])
    assert len(decoder(heads, 1).decode(heads)) == 3


def test_invalid_heads_and_iou(heads):
    with pytest.raises(ValueError, match="iou"):
        decoder(heads, 1.1)
    model = decoder(heads)
    with pytest.raises(ValueError, match="shape"):
        model.decode({**heads, "20_81": heads["40_81"]})
    with pytest.raises(ValueError, match="duplicate"):
        decoder({**heads, "extra": heads["40_81"]})
    del heads["20_81"]
    with pytest.raises(ValueError, match="missing"):
        decoder(heads)


def test_global_limit_and_dequantization(heads):
    model = decoder(heads)
    heads["20_81"][0, 0, 0, :80] = .6
    heads["20_81"][0, 19, 19, :80] = .9
    rows = model.decode(heads)
    assert len(rows) == 100
    assert (rows[:, 4] > .8).sum() == 80
    with pytest.raises(ValueError, match="FLOAT32"):
        model.decode({**heads, "20_81": heads["20_81"].astype(np.uint8)})
    heads["20_81"][0, 0, 0, 0] = 2
    with pytest.raises(ValueError, match="probabilities"):
        model.decode(heads)
