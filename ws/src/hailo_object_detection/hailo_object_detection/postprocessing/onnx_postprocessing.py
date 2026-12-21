import json
from pathlib import Path

import numpy as np


class OnnxPostprocessor:
    """Decode YOLO26 one-to-one heads with the paired ONNX graph."""

    def __init__(self, profile, shape, outputs):
        import onnxruntime as ort

        config = json.loads(Path(profile["onnx_config"]).read_text())
        self.mapping = config["output_tensor_mapping"]
        if config.get("intermediate_tensors_to_add_sigmoid"):
            raise ValueError("This adapter expects raw heads consumed directly by ONNX")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            profile["onnx"], options, providers=["CPUExecutionProvider"]
        )
        inputs = {i.name: i.shape for i in self.session.get_inputs()}
        if set(self.mapping) != {o.name for o in outputs} or set(inputs) != {
            entry[0] for entry in self.mapping.values()
        }:
            raise ValueError("Tensor mapping does not cover the HEF and ONNX inputs")
        size = config["postprocess_params"]["input_size"]
        if tuple(shape[:2]) != (size, size):
            raise ValueError("ONNX input size does not match HEF")
        for output in outputs:
            name, chw = self.mapping[output.name]
            h, w, c = output.shape
            if chw != [c, h, w] or inputs[name] != [1, c, h, w]:
                raise ValueError(f"Incompatible tensor dimensions for {name}")
            if c != (4 if "one2one_cv2" in name else len(profile["labels"])):
                raise ValueError(f"Check box/class channels and labels for {name}")
        result, = self.session.get_outputs()
        if len(result.shape) != 3 or result.shape[-1] != 6:
            raise ValueError("Expected YOLO26 [1,N,6] output")

    def decode(self, outputs):
        feed = {
            name: np.ascontiguousarray(outputs[key].transpose(0, 3, 1, 2))
            for key, (name, _) in self.mapping.items()
        }
        return self.session.run(None, feed)[0][0]
