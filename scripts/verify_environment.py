"""Verify hardware and software environment; save results to results/environment.json."""

import json
import os
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def collect_hardware() -> dict:
    import psutil

    cpu = {}
    cpu["name"] = platform.processor()
    cpu["physical_cores"] = psutil.cpu_count(logical=False)
    cpu["logical_processors"] = psutil.cpu_count(logical=True)
    cpu["max_freq_mhz"] = getattr(psutil.cpu_freq(), "max", None)

    # Prime counter before reading baseline
    psutil.cpu_percent(interval=None)
    time.sleep(1.0)
    cpu["baseline_pct"] = psutil.cpu_percent(interval=1.0)

    mem = psutil.virtual_memory()
    memory = {
        "total_gb": round(mem.total / 1e9, 2),
        "available_gb": round(mem.available / 1e9, 2),
        "used_pct": mem.percent,
    }

    disk_usage = psutil.disk_usage("/")
    disk = {
        "total_gb": round(disk_usage.total / 1e9, 1),
        "free_gb": round(disk_usage.free / 1e9, 1),
    }

    return {"cpu": cpu, "memory": memory, "disk": disk}


def collect_software() -> dict:
    sw: dict = {
        "python_version": sys.version,
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "os": platform.system(),
        "os_release": platform.release(),
        "os_version": platform.version(),
        "architecture": platform.architecture()[0],
    }

    packages = {}
    for pkg in ["torch", "ultralytics", "openvino", "cv2", "numpy", "psutil"]:
        try:
            if pkg == "cv2":
                import cv2
                packages["opencv"] = cv2.__version__
            elif pkg == "torch":
                import torch
                packages["torch"] = torch.__version__
                packages["torch_cuda_available"] = torch.cuda.is_available()
            elif pkg == "ultralytics":
                import ultralytics
                packages["ultralytics"] = ultralytics.__version__
            elif pkg == "openvino":
                import openvino
                packages["openvino"] = openvino.__version__
            elif pkg == "numpy":
                import numpy as np
                packages["numpy"] = np.__version__
            elif pkg == "psutil":
                import psutil
                packages["psutil"] = psutil.__version__
        except ImportError:
            packages[pkg] = "NOT INSTALLED"

    sw["packages"] = packages
    return sw


def main() -> None:
    print("Circuit Sentinal V2 — Environment Verification")
    print("=" * 50)

    result = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "measurement_conditions": "Idle system, single process, no active inference",
        "hardware": collect_hardware(),
        "software": collect_software(),
    }

    hw = result["hardware"]
    sw = result["software"]

    print(f"\nOS:              {sw['os']} {sw['os_release']}")
    print(f"Python:          {sw['python_version'].split()[0]}")
    print(f"CPU:             {hw['cpu']['name']}")
    print(f"Physical cores:  {hw['cpu']['physical_cores']}")
    print(f"Logical procs:   {hw['cpu']['logical_processors']}")
    print(f"RAM total:       {hw['memory']['total_gb']} GB")
    print(f"RAM available:   {hw['memory']['available_gb']} GB")
    print(f"Disk free:       {hw['disk']['free_gb']} GB")
    print(f"Baseline CPU:    {hw['cpu']['baseline_pct']}%")

    print("\nKey packages:")
    for k, v in sw["packages"].items():
        print(f"  {k:<24} {v}")

    out = Path("results/environment.json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, indent=2))
    print(f"\nSaved: {out}")


if __name__ == "__main__":
    main()
