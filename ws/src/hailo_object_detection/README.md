# PiCar-X Hailo-8 detector

Run from the project root on ROS 2 Jazzy. Requires HailoRT with a matching
Python binding, NumPy, OpenCV, cv_bridge, PyYAML, psutil and (for YOLO26)
ONNX Runtime. The model paths are in `config/models.yaml`.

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

The camera defaults to 640×480. Both models use RGB letterboxed to the HEF
input, batch one.

For direct launch or topic inspection:

```bash
source ~/ros2_jazzy/install/setup.bash
source ws/install/setup.bash
ros2 launch hailo_object_detection detection.launch.py model:=yolo26s_coco
```

`make all.run MODEL=yolo26s_coco` passes the profile to full bringup.
Use standalone camera and detection targets to isolate detector performance.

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
  optional drawing and logging. `inference_ms` includes the HailoRT call and
  transfers; `postprocess_ms` includes host decoding and ONNX when selected.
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
names, shapes and class channels after compiling. The adapter transposes NHWC
to NCHW and reads `[1,N,6]` xyxy pixel coordinates, score and class. It uses
one ONNX intra/inter-op thread and applies no additional NMS.

```bash
python3 -m pytest -q ws/src/hailo_object_detection/test/test_{preprocessing,postprocessing,damoyolo}.py
```

## References

- [Seeed DAMO-YOLO demo and letterboxing helper](https://github.com/Seeed-Projects/reComputer-Hailo8-CV/tree/d218dc6dd6982d73eb4ac4b110c4beed182b3a76/src/rpi5_hailo8_damoyolo_tinynas_l25_s) — reference for centered black letterboxing.
- Hailo Model Zoo v2.20.0: [`nanodet_split` decoder](https://github.com/hailo-ai/hailo_model_zoo/blob/v2.20.0/hailo_model_zoo/core/postprocessing/detection/nanodet.py) and [DAMO configuration](https://github.com/hailo-ai/hailo_model_zoo/blob/v2.20.0/hailo_model_zoo/cfg/base/damoyolo.yaml), which specifies `centered: false`.
- [Hailo Apps](https://github.com/hailo-ai/hailo-apps) — reference for the YOLO26 HEF and ONNX postprocessing pipeline.
