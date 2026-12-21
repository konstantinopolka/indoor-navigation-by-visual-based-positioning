import numpy as np
import pytest

from hailo_object_detection.preprocessing import preprocess


@pytest.mark.parametrize("w,h", [(800, 600), (640, 480)])
def test_letterbox_and_clipping(w, h):
    image = np.zeros((h, w, 3), np.uint8)
    tensor, transform = preprocess(image, (640, 640, 3))
    assert tensor.shape == (1, 640, 640, 3)
    assert tensor[0, 79, 0, 0] == 114 and tensor[0, 80, 0, 0] == 0
    assert transform.restore((0, 0, 641, 640)) == (0, 0, w, h)
    assert transform.restore((160, 200, 480, 440)) == (w/4, h/4, 3*w/4, 3*h/4)
