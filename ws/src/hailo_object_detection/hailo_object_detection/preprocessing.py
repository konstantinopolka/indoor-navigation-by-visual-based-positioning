from dataclasses import dataclass

import cv2
import numpy as np

DEFAULT_PADDING_COLOR = 114
BLACK_PADDING_COLOR = 0


@dataclass(frozen=True)
class Transform:
    width: int
    height: int
    left: float
    top: float
    sx: float
    sy: float

    def restore(self, box):
        """Map model-space xyxy pixels to clipped camera coordinates."""
        x1, y1, x2, y2 = box
        return (
            min(self.width, max(0, (x1 - self.left) / self.sx)),
            min(self.height, max(0, (y1 - self.top) / self.sy)),
            min(self.width, max(0, (x2 - self.left) / self.sx)),
            min(self.height, max(0, (y2 - self.top) / self.sy)),
        )


def preprocess(rgb, shape, *, padding_color=DEFAULT_PADDING_COLOR, use_nominal_geometry=False):
    """Letterbox an RGB image and return the geometry used to restore boxes."""
    h, w, channels = shape
    ih, iw = rgb.shape[:2]
    ratio = min(w / iw, h / ih)
    rw, rh = round(iw * ratio), round(ih * ratio)
    pad_width, pad_height = w - rw, h - rh
    left, top = pad_width // 2, pad_height // 2
    image = np.full((h, w, channels), padding_color, dtype=np.uint8)
    image[top:top + rh, left:left + rw] = cv2.resize(rgb, (rw, rh))
    if use_nominal_geometry:
        transform = Transform(iw, ih, pad_width / 2, pad_height / 2, ratio, ratio)
    else:
        transform = Transform(iw, ih, left, top, rw / iw, rh / ih)
    return image[None], transform
