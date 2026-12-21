from contextlib import ExitStack

import hailo_platform as hp

from hailo_object_detection.postprocessing.base import restore
from hailo_object_detection.postprocessing.hailo_nms import HailoNms
from hailo_object_detection.postprocessing.onnx_postprocessing import OnnxPostprocessor
from hailo_object_detection.preprocessing import preprocess


class HailoInference:
    """Synchronous batch-one engine shared by ROS and offline callers."""

    def __init__(self, profile, threshold):
        if not 0 <= threshold <= 1:
            raise ValueError("confidence_threshold must be between 0 and 1")
        self.threshold = threshold
        self.labels = profile["labels"]
        self.hef = hp.HEF(profile["hef"])
        stream, = self.hef.get_input_vstream_infos()
        self.input_shape = stream.shape
        self.name = stream.name
        backend = {"hailo_nms": HailoNms, "onnx": OnnxPostprocessor}[profile["backend"]]
        self.decoder = backend(profile, stream.shape, self.hef.get_output_vstream_infos())
        with ExitStack() as stack:
            device = stack.enter_context(hp.VDevice())
            params = hp.ConfigureParams.create_from_hef(
                self.hef, interface=hp.HailoStreamInterface.PCIe
            )
            group, = device.configure(self.hef, params)
            inputs = hp.InputVStreamParams.make(group, format_type=hp.FormatType.UINT8)
            outputs = hp.OutputVStreamParams.make(group, format_type=hp.FormatType.FLOAT32)
            self.pipeline = stack.enter_context(hp.InferVStreams(group, inputs, outputs))
            stack.enter_context(group.activate(group.create_params()))
            self.resources = stack.pop_all()

    def process(self, rgb):
        tensor, transform = preprocess(rgb, self.input_shape)
        raw = self.pipeline.infer({self.name: tensor})
        return restore(self.decoder.decode(raw), transform, self.threshold, len(self.labels))

    def close(self):
        self.resources.close()
