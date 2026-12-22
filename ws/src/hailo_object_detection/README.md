# PiCar-X object detector

Run from the project root on ROS 2 Jazzy. The detector uses NumPy, OpenCV,
cv_bridge, PyYAML, and psutil. Hailo inference requires HailoRT with a matching
Python binding. Both YOLO26s modes use ONNX Runtime. Model paths are in
`config/models.yaml`.

```bash
make camera.build
make detection.build
make camera.run WIDTH=800 HEIGHT=600
make detection.run MODEL=yolov11s_coco LOG_DETECTIONS=true
make detection.stop
make detection.run MODEL=yolo26s_coco ANNOTATE=true
make detection.stop
make detection.run MODEL=damoyolo_s_coco LOG_DETECTIONS=true
make detection.stop
make camera.stop
```

The camera defaults to 640×480. All profiles use batch-one RGB letterboxing
to the model input size.

For direct launch or topic inspection:

```bash
source ~/ros2_jazzy/install/setup.bash
source ws/install/setup.bash
ros2 launch hailo_object_detection detection.launch.py model:=yolo26s_coco
```

## Run YOLO26s on CPU or Hailo-8

```bash
make detection.run MODEL=yolo26s_coco INFERENCE_DEVICE=cpu
make detection.stop
make detection.run MODEL=yolo26s_coco INFERENCE_DEVICE=hailo
```

`hailo` is the default and supports all three profiles. `cpu` supports
YOLO26s only and needs `neural_onnx`, `onnx`, `onnx_config`, and the labels
listed in its profile. It runs without a HEF, HailoRT, or a Hailo device.
Keep the matched neural and postprocessing ONNX files external to Git.

Both modes use the same letterboxed image and postprocessing ONNX graph.
The HEF receives NHWC `uint8` RGB; the CPU neural graph receives NCHW
`float32` RGB divided by `255`. The quantized HEF and floating-point CPU
graph can yield different scores and boxes.

Set `CPU_INTRA_OP_THREADS` and `CPU_INTER_OP_THREADS` in Make, or
`cpu_intra_op_threads` and `cpu_inter_op_threads` in ROS launch. Both default
to `1` and affect the CPU neural session only. It uses sequential graph
execution with one inter-op thread and parallel execution above one. The
shared postprocessing session remains single-threaded. Startup logs and metrics
identify the device and, in CPU mode, both thread settings.

```bash
ros2 launch hailo_object_detection detection.launch.py model:=yolo26s_coco \
    inference_device:=cpu cpu_intra_op_threads:=2 cpu_inter_op_threads:=1
```

Full bringup (`make all.run`) accepts the same Make variables. Use standalone
detector and camera targets to isolate detector performance.

## Interfaces

- `/camera/image_raw` (`sensor_msgs/Image`): subscription depth one.
- `/hailo/detections` (`vision_msgs/Detection2DArray`): original header,
  numeric zero-based class IDs as strings, original image pixel coordinates.
  Successful frames without detections publish an empty array.
- `/hailo/annotated_image` (`sensor_msgs/Image`): enabled by
  `publish_annotated_image:=true`; drawing occurs only with subscribers.
- `/hailo/metrics` (`diagnostic_msgs/DiagnosticArray`): inspect with
  `ros2 topic echo /hailo/metrics`. Counters are cumulative. FPS and mean
  durations/detection counts cover the latest window. Idle windows omit means.
  `processing_ms` spans callback entry through detection publication, excluding
  optional drawing and logging. `preprocess_ms` includes letterboxing and
  any CPU neural-input conversion. `inference_ms` measures the neural call
  (including HailoRT transfers in Hailo mode). `postprocess_ms` includes
  converting the raw heads for the decoder, decoding, and coordinate restoration.
  CPU percentages are system-wide and per process (100% per core for process);
  RSS uses decimal MB. Temperature reads Pi thermal zone 0 when available.

Startup options live in `config/detector.yaml`. Restart to change profiles.
For benchmarking disable annotations and per-detection logging. Window means
cannot determine percentiles, transport losses or camera-to-consumer latency.
Use timestamp-matched source/output records for these; obtain ground truth,
energy and accelerator telemetry separately. No benchmark or training runs
are performed by this package.

## New profiles

Add a unique key in `config/models.yaml` or pass `registry:=/path/to/models.yaml`.
Paths resolve relative to the registry. Supply one line per class in model
index order. Rebuild to install new config files. Keep binaries external.
`hailo_nms` expects a single by-class normalized yxyx output. The supplied
YOLO11s HEF has a 0.2 score floor; lowering the node threshold cannot recover
discarded predictions. `onnx` expects the paired one-to-one YOLO26 graph and
an explicit mapping like `config/onnx/config_onnx_yolo26s.json`. Update input
names, shapes and class channels after compiling. The adapter maps HEF output
names and transposes NHWC to NCHW in Hailo mode; in CPU mode it takes the
named NCHW heads directly. It reads `[1,N,6]` xyxy pixel coordinates, score,
and class and applies no additional NMS.

## Verification

```bash
python3 -m pytest -q ws/src/hailo_object_detection/test/test_{preprocessing,postprocessing,damoyolo,model_config,inference,detector_device}.py
```

To compare split CPU inference against the original full YOLO26s export on
the same input tensor, provide the directory containing all three ONNX files
and the directory containing `room.png`, `bus.jpg`, and `zidane.jpg`:

```bash
YOLO26S_ONNX_DIR="$HOME/projects/onnx-split/models/yolo26s-stock" \
YOLO26S_IMAGE_DIR=/usr/local/hailo/resources/images \
python3 -m pytest -q -s ws/src/hailo_object_detection/test/test_yolo26s_onnx_parity.py
```

## References

- [Seeed DAMO-YOLO demo and letterboxing helper](https://github.com/Seeed-Projects/reComputer-Hailo8-CV/tree/d218dc6dd6982d73eb4ac4b110c4beed182b3a76/src/rpi5_hailo8_damoyolo_tinynas_l25_s) — reference for centered black letterboxing.
- Hailo Model Zoo v2.20.0: [`nanodet_split` decoder](https://github.com/hailo-ai/hailo_model_zoo/blob/v2.20.0/hailo_model_zoo/core/postprocessing/detection/nanodet.py) and [DAMO configuration](https://github.com/hailo-ai/hailo_model_zoo/blob/v2.20.0/hailo_model_zoo/cfg/base/damoyolo.yaml), which specifies `centered: false`.
- [Hailo Apps](https://github.com/hailo-ai/hailo-apps) — reference for the YOLO26 HEF and ONNX postprocessing pipeline.
- [Seeed YOLO26s deployment](https://github.com/Seeed-Projects/reComputer-Hailo8-CV/tree/d218dc6dd6982d73eb4ac4b110c4beed182b3a76/src/rpi5_hailo8_yolo26s) — source for the installed HEF's in-network RGB `/255` normalization.
