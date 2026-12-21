from contextlib import ExitStack
from time import perf_counter_ns

import hailo_platform as hp

from hailo_object_detection.postprocessing import DAMOYOLO_BACKEND, HAILO_NMS_BACKEND, ONNX_BACKEND
from hailo_object_detection.postprocessing.base import restore
from hailo_object_detection.postprocessing.damoyolo import DamoYoloPostprocessor
from hailo_object_detection.postprocessing.hailo_nms import HailoNms
from hailo_object_detection.postprocessing.onnx_postprocessing import OnnxPostprocessor
from hailo_object_detection.preprocessing import BLACK_PADDING_COLOR, preprocess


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
        backend = {
            HAILO_NMS_BACKEND: HailoNms,
            ONNX_BACKEND: OnnxPostprocessor,
            DAMOYOLO_BACKEND: DamoYoloPostprocessor,
        }[profile["backend"]]
        self.preprocessing_options = {}
        decoder_options = {}
        # DAMO performs candidate filtering before class-aware host NMS.
        if backend is DamoYoloPostprocessor:
            self.preprocessing_options.update(
                padding_color=BLACK_PADDING_COLOR, use_nominal_geometry=True
            )
            decoder_options["threshold"] = threshold
        self.decoder = backend(
            profile, stream.shape, self.hef.get_output_vstream_infos(), **decoder_options
        )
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
        start = perf_counter_ns()
        tensor, transform = preprocess(rgb, self.input_shape, **self.preprocessing_options)
        ready = perf_counter_ns()
        raw = self.pipeline.infer({self.name: tensor})
        inferred = perf_counter_ns()
        results = restore(self.decoder.decode(raw), transform, self.threshold, len(self.labels))
        return results, {
            "preprocess_ms": (ready - start) / 1e6,
            "inference_ms": (inferred - ready) / 1e6,
            "postprocess_ms": (perf_counter_ns() - inferred) / 1e6,
        }

    def close(self):
        self.resources.close()
