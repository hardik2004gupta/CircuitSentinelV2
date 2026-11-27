"""Export a verified PCB-trained PyTorch checkpoint to OpenVINO format."""

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def export_openvino(pt_path: Path, input_size: int, output_dir: Path) -> dict:
    from ultralytics import YOLO

    if not pt_path.exists():
        raise FileNotFoundError(f"Checkpoint not found: {pt_path}")

    print(f"Source:      {pt_path}")
    print(f"Input size:  {input_size}")
    print(f"Output dir:  {output_dir}")
    print(f"Format:      OpenVINO FP32, batch=1, static shape")

    model = YOLO(str(pt_path))

    # Export to OpenVINO; Ultralytics places output next to the .pt file
    export_result = model.export(
        format="openvino",
        imgsz=input_size,
        batch=1,
        dynamic=False,
        half=False,
    )

    # Ultralytics creates a directory named <stem>_openvino_model next to .pt
    candidate = pt_path.parent / f"{pt_path.stem}_openvino_model"
    if not candidate.exists():
        raise RuntimeError(
            f"Expected export directory not found: {candidate}\n"
            f"Ultralytics returned: {export_result}"
        )

    # Move to the target output directory
    if output_dir.exists():
        shutil.rmtree(output_dir)
    shutil.move(str(candidate), str(output_dir))
    print(f"Moved export to: {output_dir}")

    xml_files = list(output_dir.glob("*.xml"))
    bin_files = list(output_dir.glob("*.bin"))
    if not xml_files:
        raise RuntimeError("Export completed but no .xml file found")

    result = {
        "source_pt": str(pt_path),
        "source_hash": sha256(pt_path),
        "output_dir": str(output_dir),
        "input_size": input_size,
        "batch": 1,
        "dynamic": False,
        "precision": "FP32",
        "xml_file": str(xml_files[0]),
        "xml_hash": sha256(xml_files[0]),
    }
    if bin_files:
        result["bin_hash"] = sha256(bin_files[0])

    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Export PCB checkpoint to OpenVINO")
    parser.add_argument("--pt", default="models/best.pt", help="Source .pt checkpoint")
    parser.add_argument("--output", default="models/best_openvino_model", help="Output directory")
    parser.add_argument("--input-size", type=int, default=416)
    args = parser.parse_args()

    print("Circuit Sentinal V2 — OpenVINO Export")
    print("=" * 50)

    result = export_openvino(Path(args.pt), args.input_size, Path(args.output))

    out = Path("results/export_config.json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, indent=2))

    print("\nExport complete.")
    print(f"XML:  {result['xml_file']}")
    print(f"Hash: {result['xml_hash']}")
    print(f"Saved config: {out}")


if __name__ == "__main__":
    main()
