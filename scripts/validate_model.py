"""Validate model artifact, class mapping, and PyTorch vs OpenVINO agreement."""

import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np


REQUIRED_CLASSES = {
    "open_circuit", "short_circuit", "mouse_bite",
    "spur", "spurious_copper", "missing_hole",
}


def _iou(a: list, b: list) -> float:
    """IoU between two [x1, y1, x2, y2] boxes."""
    ix1 = max(a[0], b[0])
    iy1 = max(a[1], b[1])
    ix2 = min(a[2], b[2])
    iy2 = min(a[3], b[3])
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def validate_artifact(model_path: Path, runtime: str, input_size: int) -> dict:
    report = {"runtime": runtime, "path": str(model_path), "checks": {}}

    # Existence check
    report["checks"]["artifact_exists"] = model_path.exists()
    if not model_path.exists():
        report["status"] = "FAIL"
        return report

    from app.detector import PCBDetector
    from app.schemas import REQUIRED_CLASSES as SCHEMA_CLASSES

    try:
        t0 = time.perf_counter()
        det = PCBDetector(model_path, runtime=runtime, input_size=input_size, candidate_conf=0.05)
        load_ms = (time.perf_counter() - t0) * 1000
        report["checks"]["model_loads"] = True
        report["load_ms"] = round(load_ms, 1)
    except Exception as e:
        report["checks"]["model_loads"] = False
        report["load_error"] = str(e)
        report["status"] = "FAIL"
        return report

    # Class mapping check
    info = det.model_info
    report["class_map"] = info.class_map
    report["model_hash"] = info.model_hash
    model_classes = set(info.class_map.values())
    matched = REQUIRED_CLASSES & model_classes
    report["checks"]["class_mapping_complete"] = matched == REQUIRED_CLASSES
    report["matched_classes"] = sorted(matched)
    report["missing_classes"] = sorted(REQUIRED_CLASSES - model_classes)

    # Inference on a black image (geometry/shape check, not accuracy)
    dummy = np.zeros((input_size, input_size, 3), dtype=np.uint8)
    result = det.predict(dummy)
    report["checks"]["inference_runs"] = True
    report["checks"]["result_shape_valid"] = (
        result.image_width == input_size and result.image_height == input_size
    )

    # Confidence bounds check
    conf_ok = all(0.0 <= d.confidence_raw <= 1.0 for d in result.detections)
    report["checks"]["confidence_bounds_valid"] = conf_ok

    # Geometry check
    geom_ok = all(
        d.x1 >= 0 and d.y1 >= 0 and d.x2 <= result.image_width
        and d.y2 <= result.image_height and d.x2 > d.x1 and d.y2 > d.y1
        for d in result.detections
    )
    report["checks"]["geometry_valid"] = geom_ok
    report["detections_on_black"] = len(result.detections)
    report["timing_ms"] = {
        "preprocess": round(result.timing.preprocess_ms, 2),
        "model": round(result.timing.model_ms, 2),
        "postprocess": round(result.timing.postprocess_ms, 2),
    }

    report["status"] = "PASS" if all(report["checks"].values()) else "PARTIAL"
    return report


def compare_runtimes(pt_path: Path, ov_path: Path, input_size: int,
                     test_image: np.ndarray) -> dict:
    """Compare PyTorch vs OpenVINO on the same image."""
    from app.detector import PCBDetector

    report: dict = {}
    detectors = {}
    for name, path, rt in [("pytorch", pt_path, "pytorch"), ("openvino", ov_path, "openvino")]:
        if not path.exists():
            report[name] = {"available": False}
            continue
        try:
            detectors[name] = PCBDetector(path, runtime=rt, input_size=input_size, candidate_conf=0.05)
            report[name] = {"available": True}
        except Exception as e:
            report[name] = {"available": False, "error": str(e)}

    if "pytorch" not in detectors or "openvino" not in detectors:
        report["comparison"] = "skipped — one or both runtimes unavailable"
        return report

    r_pt = detectors["pytorch"].predict(test_image)
    r_ov = detectors["openvino"].predict(test_image)

    report["pytorch"]["detections"] = len(r_pt.detections)
    report["pytorch"]["latency_ms"] = round(r_pt.timing.model_ms, 1)
    report["openvino"]["detections"] = len(r_ov.detections)
    report["openvino"]["latency_ms"] = round(r_ov.timing.model_ms, 1)

    # Match detections by class+IoU
    matches = []
    unmatched_pt = list(r_pt.detections)
    for ov_det in r_ov.detections:
        best_iou, best_pt = 0.0, None
        for pt_det in unmatched_pt:
            if pt_det.class_id == ov_det.class_id:
                iou = _iou(list(ov_det.xyxy), list(pt_det.xyxy))
                if iou > best_iou:
                    best_iou, best_pt = iou, pt_det
        if best_pt and best_iou >= 0.5:
            matches.append({
                "class": ov_det.class_name,
                "iou": round(best_iou, 3),
                "conf_pt": round(best_pt.confidence_raw, 4),
                "conf_ov": round(ov_det.confidence_raw, 4),
            })
            unmatched_pt.remove(best_pt)

    report["comparison"] = {
        "matched_at_iou_50": len(matches),
        "unmatched_pytorch": len(unmatched_pt),
        "unmatched_openvino": len(r_ov.detections) - len(matches),
        "matches": matches,
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate PCB model artifacts")
    parser.add_argument("--pt", default="models/best.pt", help="PyTorch checkpoint path")
    parser.add_argument("--ov", default="models/openvino", help="OpenVINO directory path")
    parser.add_argument("--input-size", type=int, default=416)
    parser.add_argument("--test-image", default=None, help="Optional test image path")
    args = parser.parse_args()

    print("Circuit Sentinal V2 — Model Validation")
    print("=" * 50)

    results = {}

    # Validate PyTorch
    print("\n[1/3] Validating PyTorch checkpoint...")
    results["pytorch"] = validate_artifact(Path(args.pt), "pytorch", args.input_size)
    for k, v in results["pytorch"]["checks"].items():
        status = "✓" if v else "✗"
        print(f"  {status} {k}")
    print(f"  Status: {results['pytorch']['status']}")

    # Validate OpenVINO
    print("\n[2/3] Validating OpenVINO export...")
    results["openvino"] = validate_artifact(Path(args.ov), "openvino", args.input_size)
    for k, v in results["openvino"]["checks"].items():
        status = "✓" if v else "✗"
        print(f"  {status} {k}")
    print(f"  Status: {results['openvino']['status']}")

    # Runtime comparison
    print("\n[3/3] Comparing runtimes...")
    test_img = np.zeros((args.input_size, args.input_size, 3), dtype=np.uint8)
    if args.test_image and Path(args.test_image).exists():
        test_img = cv2.imread(args.test_image)
        print(f"  Using test image: {args.test_image}")
    else:
        print("  Using blank test image (no ground truth; checking output agreement)")

    results["comparison"] = compare_runtimes(
        Path(args.pt), Path(args.ov), args.input_size, test_img
    )
    comp = results["comparison"].get("comparison", {})
    if isinstance(comp, dict):
        print(f"  Matched detections (IoU≥0.5): {comp.get('matched_at_iou_50', 'N/A')}")
        print(f"  Unmatched PyTorch: {comp.get('unmatched_pytorch', 'N/A')}")
        print(f"  Unmatched OpenVINO: {comp.get('unmatched_openvino', 'N/A')}")
    else:
        print(f"  {comp}")

    out = Path("results/model_validation.json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(results, indent=2))
    print(f"\nSaved: {out}")

    any_fail = any(r.get("status") == "FAIL" for r in results.values() if isinstance(r, dict))
    if any_fail:
        sys.exit(1)


if __name__ == "__main__":
    main()
