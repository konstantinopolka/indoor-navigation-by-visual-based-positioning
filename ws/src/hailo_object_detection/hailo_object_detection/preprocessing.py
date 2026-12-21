from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class Transform:
    width: int
    height: int
    left: int
    top: int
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


def preprocess(rgb, shape):
    h, w, _ = shape
    ih, iw = rgb.shape[:2]
    ratio = min(w / iw, h / ih)
    rw, rh = round(iw * ratio), round(ih * ratio)
    left, top = (w - rw) // 2, (h - rh) // 2
    tensor = np.full((1, h, w, 3), 114, dtype=np.uint8)
    tensor[0, top:top + rh, left:left + rw] = cv2.resize(rgb, (rw, rh))
    return tensor, Transform(iw, ih, left, top, rw / iw, rh / ih)
