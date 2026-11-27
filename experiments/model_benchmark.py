"""Preliminary CPU inference benchmark: measure latency and resource usage per profile."""

import argparse
import csv
import json
import time
from pathlib import Path

import numpy as np
import psutil


PROFILES = [
    {"id": "A", "runtime": "pytorch",  "input_size": 640},
    {"id": "B", "runtime": "openvino", "input_size": 416},
    {"id": "C", "runtime": "openvino", "input_size": 320},
    {"id": "D", "runtime": "openvino", "input_size": 640},
]

WARMUP_N = 10
MEASURE_N = 50


def _cpu_normalized() -> float:
    """Normalized app CPU: process% / logical_cores, capped at 100%."""
    proc = psutil.Process()
    pct = proc.cpu_percent(interval=None)
    return min(100.0, pct / psutil.cpu_count(logical=True))


def benchmark_profile(profile: dict, warmup: int, measure: int) -> dict | None:
    from app.detector import PCBDetector

    runtime = profile["runtime"]
    imgsz = profile["input_size"]

    if runtime == "pytorch":
        path = Path("models/best.pt")
    else:
        path = Path("models/best_openvino_model")

    if not path.exists():
        print(f"  Profile {profile['id']}: SKIPPED — {path} not found")
        return None

    print(f"  Loading {runtime} @ {imgsz}px...")
    try:
        t_load = time.perf_counter()
        det = PCBDetector(path, runtime=runtime, input_size=imgsz,
                          candidate_conf=0.05, inference_threads=2)
        load_ms = (time.perf_counter() - t_load) * 1000
    except Exception as e:
        print(f"  Profile {profile['id']}: FAILED to load — {e}")
        return None

    dummy = np.zeros((imgsz, imgsz, 3), dtype=np.uint8)

    # Prime psutil
    proc = psutil.Process()
    proc.cpu_percent(interval=None)
    psutil.cpu_percent(interval=None)

    # Warmup
    print(f"  Warming up ({warmup} inferences)...")
    for _ in range(warmup):
        det.predict(dummy)

    # Measurement
    print(f"  Measuring ({measure} inferences)...")
    model_latencies = []
    total_latencies = []
    system_cpus = []
    app_cpus = []
    rss_mbs = []

    for _ in range(measure):
        # Sample CPU before inference
        sys_cpu = psutil.cpu_percent(interval=None)
        app_cpu = _cpu_normalized()

        t0 = time.perf_counter()
        result = det.predict(dummy)
        total_ms = (time.perf_counter() - t0) * 1000

        model_latencies.append(result.timing.model_ms)
        total_latencies.append(total_ms)
        system_cpus.append(sys_cpu)
        app_cpus.append(app_cpu)
        rss_mbs.append(proc.memory_info().rss / 1e6)

    model_latencies_arr = np.array(model_latencies)
    total_latencies_arr = np.array(total_latencies)

    result_dict = {
        "profile_id": profile["id"],
        "runtime": runtime,
        "input_size": imgsz,
        "warmup_n": warmup,
        "measure_n": measure,
        "load_ms": round(load_ms, 1),
        "model_latency_ms": {
            "mean": round(float(np.mean(model_latencies_arr)), 1),
            "median": round(float(np.median(model_latencies_arr)), 1),
            "p95": round(float(np.percentile(model_latencies_arr, 95)), 1),
            "max": round(float(np.max(model_latencies_arr)), 1),
        },
        "total_latency_ms": {
            "mean": round(float(np.mean(total_latencies_arr)), 1),
            "p95": round(float(np.percentile(total_latencies_arr, 95)), 1),
        },
        "throughput_fps": round(1000.0 / float(np.mean(model_latencies_arr)), 1),
        "system_cpu_pct": {
            "mean": round(float(np.mean(system_cpus)), 1),
            "max": round(float(np.max(system_cpus)), 1),
        },
        "app_cpu_pct_normalized": {
            "mean": round(float(np.mean(app_cpus)), 1),
            "max": round(float(np.max(app_cpus)), 1),
        },
        "rss_mb": {
            "mean": round(float(np.mean(rss_mbs)), 0),
            "max": round(float(np.max(rss_mbs)), 0),
        },
    }

    print(f"  → mean={result_dict['model_latency_ms']['mean']} ms  "
          f"p95={result_dict['model_latency_ms']['p95']} ms  "
          f"fps~{result_dict['throughput_fps']}  "
          f"CPU≈{result_dict['system_cpu_pct']['mean']}%")

    return result_dict


def main() -> None:
    parser = argparse.ArgumentParser(description="PCB inference benchmark")
    parser.add_argument("--warmup", type=int, default=WARMUP_N)
    parser.add_argument("--measure", type=int, default=MEASURE_N)
    args = parser.parse_args()

    print("Circuit Sentinal V2 — Model Benchmark")
    print("=" * 50)
    print(f"Warmup: {args.warmup}  Measure: {args.measure}")
    print()

    all_results = []
    for profile in PROFILES:
        print(f"Profile {profile['id']}: {profile['runtime']} @ {profile['input_size']}px")
        r = benchmark_profile(profile, args.warmup, args.measure)
        if r:
            all_results.append(r)
        print()

    if not all_results:
        print("No profiles completed — model files not found.")
        return

    # Select provisional deployment profile: best latency that is OpenVINO
    ov_results = [r for r in all_results if r["runtime"] == "openvino"]
    if ov_results:
        # Prefer 416 if available; else lowest latency
        preferred = next((r for r in ov_results if r["input_size"] == 416), None)
        if not preferred:
            preferred = min(ov_results, key=lambda r: r["model_latency_ms"]["mean"])
        print(f"Provisional deployment profile: {preferred['profile_id']} — "
              f"{preferred['runtime']} @ {preferred['input_size']}px  "
              f"(mean model latency {preferred['model_latency_ms']['mean']} ms)")
        for r in all_results:
            r["provisional_deployment"] = r["profile_id"] == preferred["profile_id"]

    # Save results
    out_dir = Path("results")
    out_dir.mkdir(exist_ok=True)

    json_path = out_dir / "model_benchmark.json"
    json_path.write_text(json.dumps(all_results, indent=2))
    print(f"\nSaved: {json_path}")

    csv_path = out_dir / "model_benchmark.csv"
    if all_results:
        fieldnames = [
            "profile_id", "runtime", "input_size",
            "model_latency_mean_ms", "model_latency_p95_ms", "throughput_fps",
            "system_cpu_mean_pct", "app_cpu_normalized_mean_pct",
            "rss_mean_mb", "provisional_deployment",
        ]
        with open(csv_path, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for r in all_results:
                writer.writerow({
                    "profile_id": r["profile_id"],
                    "runtime": r["runtime"],
                    "input_size": r["input_size"],
                    "model_latency_mean_ms": r["model_latency_ms"]["mean"],
                    "model_latency_p95_ms": r["model_latency_ms"]["p95"],
                    "throughput_fps": r["throughput_fps"],
                    "system_cpu_mean_pct": r["system_cpu_pct"]["mean"],
                    "app_cpu_normalized_mean_pct": r["app_cpu_pct_normalized"]["mean"],
                    "rss_mean_mb": r["rss_mb"]["mean"],
                    "provisional_deployment": r.get("provisional_deployment", False),
                })
        print(f"Saved: {csv_path}")


if __name__ == "__main__":
    main()
