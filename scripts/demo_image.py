"""Run PCB defect inference on a single image and save annotated output."""

import argparse
import json
import sys
import time
from pathlib import Path

import cv2


def main() -> None:
    parser = argparse.ArgumentParser(description="PCB defect inference demo")
    parser.add_argument("--image", required=True, help="Input image path")
    parser.add_argument("--model", default=None, help="Model path (auto-detected if omitted)")
    parser.add_argument("--runtime", default="openvino", choices=["openvino", "pytorch"])
    parser.add_argument("--input-size", type=int, default=416)
    parser.add_argument("--conf", type=float, default=0.05, help="Minimum confidence threshold")
    args = parser.parse_args()

    image_path = Path(args.image)
    if not image_path.exists():
        print(f"ERROR: Image not found: {image_path}")
        sys.exit(1)

    # Auto-detect model path
    if args.model:
        model_path = Path(args.model)
    elif args.runtime == "openvino" and Path("models/best_openvino_model").exists():
        model_path = Path("models/best_openvino_model")
    elif Path("models/best.pt").exists():
        model_path = Path("models/best.pt")
        args.runtime = "pytorch"
    else:
        print("ERROR: No model found. Place models/best.pt or models/best_openvino_model/")
        sys.exit(1)

    from app.detector import PCBDetector

    print("Circuit Sentinal V2 — Image Inference Demo")
    print("=" * 50)
    print(f"Image:        {image_path}")
    print(f"Model:        {model_path}")
    print(f"Runtime:      {args.runtime}")
    print(f"Input size:   {args.input_size}")
    print(f"Min conf:     {args.conf}")
    print()

    # Load model
    t0 = time.perf_counter()
    detector = PCBDetector(
        model_path,
        runtime=args.runtime,
        input_size=args.input_size,
        candidate_conf=args.conf,
    )
    load_ms = (time.perf_counter() - t0) * 1000
    info = detector.model_info
    print(f"Model name:   {info.name}")
    print(f"Model hash:   {info.model_hash[:16]}...")
    print(f"Load time:    {load_ms:.0f} ms")
    print(f"Class map:    {info.class_map}")
    print()

    # Read image
    image = cv2.imread(str(image_path))
    if image is None:
        print(f"ERROR: Could not read image: {image_path}")
        sys.exit(1)
    h, w = image.shape[:2]
    print(f"Image size:   {w}×{h}")

    # Run inference
    result = detector.predict(image)
    timing = result.timing

    print(f"\nDetections:   {len(result.detections)}")
    for i, det in enumerate(result.detections, 1):
        print(f"  [{i}] {det.class_name:<20} conf={det.confidence_raw:.4f}  "
              f"box=({det.x1:.0f},{det.y1:.0f},{det.x2:.0f},{det.y2:.0f})")

    print(f"\nTiming:")
    print(f"  Preprocess:  {timing.preprocess_ms:.1f} ms")
    print(f"  Model:       {timing.model_ms:.1f} ms")
    print(f"  Postprocess: {timing.postprocess_ms:.1f} ms")
    print(f"  Total:       {timing.total_ms:.1f} ms")

    # Save annotated image
    annotated = detector.annotate(image, result)
    out_dir = Path("results")
    out_dir.mkdir(exist_ok=True)
    stem = image_path.stem
    annotated_path = out_dir / f"{stem}_annotated.jpg"
    cv2.imwrite(str(annotated_path), annotated, [cv2.IMWRITE_JPEG_QUALITY, 92])
    print(f"\nAnnotated:    {annotated_path}")

    # Save structured JSON
    prediction_data = {
        "image": str(image_path),
        "image_width": w,
        "image_height": h,
        "model": info.name,
        "runtime": args.runtime,
        "input_size": args.input_size,
        "detections": [
            {
                "class_id": d.class_id,
                "class_name": d.class_name,
                "xyxy": [d.x1, d.y1, d.x2, d.y2],
                "confidence_raw": d.confidence_raw,
            }
            for d in result.detections
        ],
        "timing_ms": {
            "preprocess": round(timing.preprocess_ms, 2),
            "model": round(timing.model_ms, 2),
            "postprocess": round(timing.postprocess_ms, 2),
            "total": round(timing.total_ms, 2),
        },
    }
    json_path = out_dir / f"{stem}_prediction.json"
    json_path.write_text(json.dumps(prediction_data, indent=2))
    print(f"Prediction:   {json_path}")


if __name__ == "__main__":
    main()
