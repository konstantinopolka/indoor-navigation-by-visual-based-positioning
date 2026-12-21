"""
DAMO-YOLO-S: Hailo Model Zoo v2.20.0 nanodet_split and Seeed conventions.

Independent implementation. See the package README for reference revisions.
"""

import numpy as np

INPUT_SIZE = 640
INPUT_CHANNELS = 3
BATCH_SIZE = 1
STRIDES = (8, 16, 32)
COCO_CLASSES = 80
CLASS_HEAD_CHANNELS = COCO_CLASSES + 1
DFL_BINS = 17
BOX_COORDINATES = 4
CORNER_DIMENSIONS = 2
BOX_HEAD_CHANNELS = BOX_COORDINATES * DFL_BINS
SCORE_COLUMN = BOX_COORDINATES
CLASS_COLUMN = SCORE_COLUMN + 1
DETECTION_COLUMNS = CLASS_COLUMN + 1
MAX_DETECTIONS = 100
NMS_UNION_EPSILON = 1e-6


def _suppress(rows, iou_threshold):
    """Apply greedy per-class suppression, then cap the detections by score."""
    lower_corners = rows[:, :CORNER_DIMENSIONS]
    upper_corners = rows[:, CORNER_DIMENSIONS:BOX_COORDINATES]
    areas = np.prod(upper_corners - lower_corners, axis=1)
    scores = rows[:, SCORE_COLUMN]
    labels = rows[:, CLASS_COLUMN]
    keep = []
    for label in np.unique(labels):
        indices = np.flatnonzero(labels == label)
        pending = indices[scores[indices].argsort()[::-1]]
        for _ in range(MAX_DETECTIONS):
            if not pending.size:
                break
            best, pending = pending[0], pending[1:]
            keep.append(best)
            lower = np.maximum(lower_corners[best], lower_corners[pending])
            upper = np.minimum(upper_corners[best], upper_corners[pending])
            intersection = np.prod(np.maximum(upper - lower, 0), axis=1)
            union = areas[best] + areas[pending] - intersection
            iou = intersection / np.maximum(union, NMS_UNION_EPSILON)
            pending = pending[iou <= iou_threshold]
    selected = rows[keep]
    if len(selected) > MAX_DETECTIONS:
        selected = selected[selected[:, SCORE_COLUMN].argsort()[::-1][:MAX_DETECTIONS]]
    return selected


class DamoYoloPostprocessor:
    """Pair NHWC heads by shape and decode every qualifying cell/class pair."""

    def __init__(self, profile, shape, outputs, *, threshold):
        input_shape = (INPUT_SIZE, INPUT_SIZE, INPUT_CHANNELS)
        if tuple(shape) != input_shape or len(profile["labels"]) != COCO_CLASSES:
            raise ValueError(f"DAMO-YOLO-S requires input {input_shape} and {COCO_CLASSES} labels")
        self.threshold = threshold
        self.iou = float(profile["nms_iou_threshold"])
        if not 0 <= self.iou <= 1:
            raise ValueError("nms_iou_threshold must be in [0, 1]")
        self.names = {}
        grid_sizes = (INPUT_SIZE // stride for stride in STRIDES)
        expected = {
            (size, size, channels)
            for size in grid_sizes
            for channels in (BOX_HEAD_CHANNELS, CLASS_HEAD_CHANNELS)
        }
        for output in outputs:
            key = tuple(output.shape)
            if key not in expected:
                raise ValueError(f"Unexpected DAMO head shape: {key}")
            if key in self.names or output.name in self.names.values():
                raise ValueError(f"duplicate DAMO head: {output.name} {key}")
            self.names[key] = output.name
        if expected != self.names.keys():
            raise ValueError(f"missing DAMO heads: {expected - self.names.keys()}")
        self.bins = np.arange(DFL_BINS, dtype=np.float32)

    def decode(self, outputs):
        heads = {}
        for shape, name in self.names.items():
            value = outputs.get(name)
            expected_shape = (BATCH_SIZE, *shape)
            if value is None or value.shape != expected_shape or value.dtype != np.float32:
                raise ValueError(f"{name}: expected FLOAT32 shape {expected_shape}")
            heads[shape] = value[0]

        candidates = []
        for stride in STRIDES:
            size = INPUT_SIZE // stride
            # Scores are already sigmoid-activated; the extra channel is excluded.
            scores = heads[size, size, CLASS_HEAD_CHANNELS][..., :COCO_CLASSES]
            if not (scores.min() >= 0 and scores.max() <= 1):
                raise ValueError("Expected dequantized DAMO probabilities in [0, 1]")
            y, x, labels = np.nonzero(scores >= self.threshold)
            if not len(labels):
                continue
            # Gather before softmax: confidence is independent of box regression.
            logits = heads[size, size, BOX_HEAD_CHANNELS][y, x].reshape(
                -1, BOX_COORDINATES, DFL_BINS
            )
            weights = np.exp(logits - logits.max(axis=-1, keepdims=True))
            weights /= weights.sum(axis=-1, keepdims=True)
            distances = (weights * self.bins).sum(axis=-1) * stride
            centers = np.column_stack((x, y)).astype(np.float32) * stride
            rows = np.empty((len(labels), DETECTION_COLUMNS), dtype=np.float32)
            rows[:, :CORNER_DIMENSIONS] = centers - distances[:, :CORNER_DIMENSIONS]
            rows[:, CORNER_DIMENSIONS:BOX_COORDINATES] = centers + distances[:, CORNER_DIMENSIONS:]
            rows[:, SCORE_COLUMN] = scores[y, x, labels]
            rows[:, CLASS_COLUMN] = labels
            candidates.append(rows)
        if not candidates:
            return np.empty((0, DETECTION_COLUMNS), dtype=np.float32)
        return _suppress(np.concatenate(candidates), self.iou)
