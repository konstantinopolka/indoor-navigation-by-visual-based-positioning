from time import perf_counter_ns

from hailo_object_detection import CPU_DEVICE, HAILO_DEVICE
from hailo_object_detection.cpu_inference import CpuRunner
from hailo_object_detection.postprocessing import DAMOYOLO_BACKEND, HAILO_NMS_BACKEND, ONNX_BACKEND
from hailo_object_detection.postprocessing.base import restore
from hailo_object_detection.postprocessing.damoyolo import DamoYoloPostprocessor
from hailo_object_detection.postprocessing.hailo_nms import HailoNms
from hailo_object_detection.postprocessing.onnx_postprocessing import OnnxPostprocessor
from hailo_object_detection.preprocessing import BLACK_PADDING_COLOR, preprocess


class DetectorInference:
    """Synchronous batch-one detection shared by ROS and offline callers."""

    def __init__(self, profile, threshold, *, inference_device=HAILO_DEVICE,
                 cpu_intra_op_threads=1, cpu_inter_op_threads=1):
        if not 0 <= threshold <= 1:
            raise ValueError("confidence_threshold must be between 0 and 1")
        self.threshold = threshold
        self.labels = profile["labels"]
        backend = profile["backend"]
        decoder_type = {
            HAILO_NMS_BACKEND: HailoNms,
            ONNX_BACKEND: OnnxPostprocessor,
            DAMOYOLO_BACKEND: DamoYoloPostprocessor,
        }[backend]
        self.preprocessing_options = {}
        decoder_options = {}
        if backend == DAMOYOLO_BACKEND:
            self.preprocessing_options.update(
                padding_color=BLACK_PADDING_COLOR, use_nominal_geometry=True
            )
            decoder_options["threshold"] = threshold
        elif backend == ONNX_BACKEND:
            decoder_options["inference_device"] = inference_device

        if inference_device == CPU_DEVICE:
            if backend != ONNX_BACKEND or not profile.get("neural_onnx"):
                raise ValueError("cpu requires an ONNX profile with neural_onnx")
            self.runner = CpuRunner(
                profile["neural_onnx"],
                intra_op_threads=cpu_intra_op_threads, inter_op_threads=cpu_inter_op_threads,
            )
        elif inference_device == HAILO_DEVICE:
            from hailo_object_detection.hailo_inference import HailoRunner

            self.runner = HailoRunner(profile["hef"])
        else:
            raise ValueError(f"Unsupported inference_device: {inference_device}")

        self.input_shape = self.runner.input_shape
        try:
            self.decoder = decoder_type(
                profile, self.input_shape, self.runner.outputs, **decoder_options
            )
        except BaseException:
            self.runner.close()
            raise

    def process(self, rgb):
        start = perf_counter_ns()
        tensor, transform = preprocess(rgb, self.input_shape, **self.preprocessing_options)
        prepared = self.runner.prepare(tensor)
        ready = perf_counter_ns()
        raw = self.runner.infer(prepared)
        inferred = perf_counter_ns()
        results = restore(self.decoder.decode(raw), transform, self.threshold, len(self.labels))
        return results, {
            "preprocess_ms": (ready - start) / 1e6,
            "inference_ms": (inferred - ready) / 1e6,
            "postprocess_ms": (perf_counter_ns() - inferred) / 1e6,
        }

    def close(self):
        self.runner.close()
