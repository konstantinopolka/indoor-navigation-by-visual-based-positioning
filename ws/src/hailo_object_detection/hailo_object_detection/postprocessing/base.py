from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Detection:
    class_id: int
    confidence: float
    box: tuple  # xyxy pixels


def restore(rows, transform, threshold, classes):
    results = []
    for x1, y1, x2, y2, score, label in rows:
        if not isfinite(score) or score < threshold:
            continue
        if not 0 <= label < classes or int(label) != label:
            raise ValueError(f"Invalid class id {label} for {classes} labels")
        box = transform.restore((x1, y1, x2, y2))
        if box[2] > box[0] and box[3] > box[1]:
            results.append(Detection(int(label), float(score), box))
    return results
