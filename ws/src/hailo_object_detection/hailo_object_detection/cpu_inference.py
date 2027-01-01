import numpy as np


YOLO26S_INPUT_SIZE = 640
RGB_CHANNELS = 3
MAX_PIXEL_VALUE = 255


class CpuRunner:
    """Run the YOLO26s neural graph with batch-one RGB input."""

    def __init__(self, neural_onnx, *, intra_op_threads, inter_op_threads):
        for name, count in (("intra", intra_op_threads), ("inter", inter_op_threads)):
            if type(count) is not int or count < 1:
                raise ValueError(f"cpu_{name}_op_threads must be a positive integer")

        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = intra_op_threads
        options.inter_op_num_threads = inter_op_threads
        options.execution_mode = (
            ort.ExecutionMode.ORT_PARALLEL if inter_op_threads > 1
            else ort.ExecutionMode.ORT_SEQUENTIAL
        )
        session = ort.InferenceSession(neural_onnx, options, providers=["CPUExecutionProvider"])
        inputs = session.get_inputs()
        size = YOLO26S_INPUT_SIZE
        expected = (1, RGB_CHANNELS, size, size)
        if (len(inputs) != 1 or tuple(inputs[0].shape) != expected
                or inputs[0].type != "tensor(float)"):
            raise ValueError(
                f"YOLO26s neural input must be a single float32 NCHW tensor {expected}"
            )
        self.session = session
        self.input_shape = (size, size, RGB_CHANNELS)
        self.name = inputs[0].name
        self.outputs = session.get_outputs()
        self.output_names = [output.name for output in self.outputs]

    def prepare(self, tensor):
        nchw = np.ascontiguousarray(tensor.transpose(0, 3, 1, 2), dtype=np.float32)
        nchw /= MAX_PIXEL_VALUE
        return nchw

    def infer(self, prepared):
        outputs = self.session.run(self.output_names, {self.name: prepared})
        return dict(zip(self.output_names, outputs))

    def close(self):
        self.session = None
