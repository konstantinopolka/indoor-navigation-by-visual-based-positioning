class HailoNms:
    def __init__(self, profile, shape, outputs):
        output, = outputs
        self.name = output.name
        self.h, self.w, _ = shape
        self.classes = len(profile["labels"])
        if output.nms_shape.number_of_classes != self.classes:
            raise ValueError("HEF NMS class count does not match labels")

    def decode(self, outputs):
        for label, rows in enumerate(outputs[self.name][0]):
            for ymin, xmin, ymax, xmax, score in rows:
                yield xmin*self.w, ymin*self.h, xmax*self.w, ymax*self.h, score, label
