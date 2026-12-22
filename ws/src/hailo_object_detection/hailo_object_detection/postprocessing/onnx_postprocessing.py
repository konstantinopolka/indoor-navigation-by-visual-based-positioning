import json
from pathlib import Path

import numpy as np

from hailo_object_detection import CPU_DEVICE, HAILO_DEVICE


YOLO26S_HEAD_COUNT = 6


class OnnxPostprocessor:
    """Decode YOLO26 one-to-one heads with the paired ONNX graph."""

    def __init__(self, profile, shape, outputs, *, inference_device=HAILO_DEVICE):
        import onnxruntime as ort

        config = json.loads(Path(profile["onnx_config"]).read_text())
        self.mapping = config["output_tensor_mapping"]
        self.inference_device = inference_device
        if inference_device == CPU_DEVICE and len(self.mapping) != YOLO26S_HEAD_COUNT:
            raise ValueError(f"YOLO26s requires {YOLO26S_HEAD_COUNT} ONNX tensor outputs")
        if config.get("intermediate_tensors_to_add_sigmoid"):
            raise ValueError("This adapter expects raw heads consumed directly by ONNX")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            profile["onnx"], options, providers=["CPUExecutionProvider"]
        )
        size = config["postprocess_params"]["input_size"]
        if tuple(shape[:2]) != (size, size):
            raise ValueError("ONNX input size does not match the inference model")
        inputs = {item.name: item for item in self.session.get_inputs()}
        expected = dict(self.mapping.values())
        heads = {output.name: output for output in outputs}
        source_names = expected if inference_device == CPU_DEVICE else self.mapping
        if (len(heads) != len(outputs) or len(expected) != len(self.mapping)
                or heads.keys() != source_names.keys() or inputs.keys() != expected.keys()):
            raise ValueError("ONNX tensor mapping does not cover the inference outputs and inputs")

        for key, (name, chw) in self.mapping.items():
            c, h, w = chw
            if inputs[name].shape != [1, c, h, w] or inputs[name].type != "tensor(float)":
                raise ValueError(f"Incompatible ONNX tensor input for {name}")
            if inference_device == CPU_DEVICE:
                head = heads[name]
                if head.shape != [1, c, h, w] or head.type != "tensor(float)":
                    raise ValueError(f"Incompatible ONNX tensor output for {name}")
            elif tuple(heads[key].shape) != (h, w, c):
                raise ValueError(f"Incompatible ONNX tensor mapping for {key}")
            if c != (4 if "one2one_cv2" in name else len(profile["labels"])):
                raise ValueError(f"Check box/class channels and labels for {name}")
        result, = self.session.get_outputs()
        if len(result.shape) != 3 or result.shape[-1] != 6:
            raise ValueError("Expected YOLO26 [1,N,6] output")

    def decode(self, outputs):
        feed = outputs
        if self.inference_device == HAILO_DEVICE:
            feed = {
                name: np.ascontiguousarray(outputs[key].transpose(0, 3, 1, 2))
                for key, (name, _) in self.mapping.items()
            }
        return self.session.run(None, feed)[0][0]
