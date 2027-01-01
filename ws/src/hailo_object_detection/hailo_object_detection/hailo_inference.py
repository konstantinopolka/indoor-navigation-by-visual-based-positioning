from contextlib import ExitStack

from hailo_object_detection.inference import DetectorInference


class HailoRunner:
    """Run the neural graph through the synchronous HailoRT pipeline."""

    def __init__(self, hef_path):
        import hailo_platform as hp

        self.hef = hp.HEF(hef_path)
        stream, = self.hef.get_input_vstream_infos()
        self.input_shape = stream.shape
        self.name = stream.name
        self.outputs = self.hef.get_output_vstream_infos()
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

    def prepare(self, tensor):
        return tensor

    def infer(self, prepared):
        return self.pipeline.infer({self.name: prepared})

    def close(self):
        self.resources.close()


class HailoInference(DetectorInference):
    """Compatibility entry point for offline Hailo callers."""

    def __init__(self, profile, threshold):
        super().__init__(profile, threshold)
        self.hef = self.runner.hef
        self.name = self.runner.name
        self.pipeline = self.runner.pipeline
