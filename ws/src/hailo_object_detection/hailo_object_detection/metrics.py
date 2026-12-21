from collections import Counter
from pathlib import Path
from time import perf_counter

import psutil


class Metrics:
    """Window averages plus cumulative frame counts; CPU sampled once per window."""

    def __init__(self):
        self.process = psutil.Process()
        self.process.cpu_percent()
        psutil.cpu_percent()
        self.start = self.last = perf_counter()
        self.received = self.processed = self.failed = self.frames = 0
        self.sums = Counter()

    def record(self, times, count):
        self.processed += 1
        self.frames += 1
        self.sums.update(times)
        self.sums["detections"] += count

    def sample(self):
        now = perf_counter()
        values = {
            "elapsed_s": now - self.start, "window_s": now - self.last,
            "received": self.received, "processed": self.processed, "failed": self.failed,
            "fps": self.frames / (now - self.last),
            "system_cpu_percent": psutil.cpu_percent(),
            "process_cpu_percent": self.process.cpu_percent(),
            "rss_mb": self.process.memory_info().rss / 1e6,
        }
        try:
            temp = Path("/sys/class/thermal/thermal_zone0/temp").read_text()
            values["cpu_temperature_c"] = int(temp) / 1000
        except (OSError, ValueError):
            pass
        if self.frames:
            values.update({k: v / self.frames for k, v in self.sums.items()})
        self.frames = 0
        self.last = now
        self.sums.clear()
        return {key: round(value, 3) for key, value in values.items()}
