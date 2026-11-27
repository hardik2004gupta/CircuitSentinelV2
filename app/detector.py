"""PCB defect detector: loads one verified PCB-trained model and runs CPU inference."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from app.schemas import Detection, InferenceTiming, ModelInfo, PredictionResult

# Supported runtimes
_RUNTIME_PYTORCH = "pytorch"
_RUNTIME_OPENVINO = "openvino"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _clip_box(x1: float, y1: float, x2: float, y2: float,
              img_w: int, img_h: int) -> tuple[float, float, float, float]:
    return (
        max(0.0, min(x1, img_w)),
        max(0.0, min(y1, img_h)),
        max(0.0, min(x2, img_w)),
        max(0.0, min(y2, img_h)),
    )


class PCBDetector:
    """Loads one PCB-trained YOLO model and runs single-image CPU inference.

    Loads the model once at construction time. Thread-unsafe: use from one
    inference thread only (the architecture mandates one in-flight inference).
    """

    def __init__(
        self,
        model_path: str | Path,
        runtime: str = _RUNTIME_OPENVINO,
        input_size: int = 416,
        inference_threads: int = 2,
        candidate_conf: float = 0.05,
    ) -> None:
        self._runtime = runtime.lower()
        self._input_size = input_size
        self._candidate_conf = candidate_conf
        self._inference_threads = inference_threads
        self._model_path = Path(model_path)
        self._model = None
        self._model_info: Optional[ModelInfo] = None

        self._load_model()

    def _load_model(self) -> None:
        if self._runtime == _RUNTIME_PYTORCH:
            self._load_pytorch()
        elif self._runtime == _RUNTIME_OPENVINO:
            self._load_openvino()
        else:
            raise ValueError(f"Unsupported runtime: '{self._runtime}'")

    def _load_pytorch(self) -> None:
        """Load model via Ultralytics (PyTorch CPU) from a .pt checkpoint."""
        from ultralytics import YOLO

        pt_path = self._model_path
        if pt_path.is_dir():
            # Accept a directory containing best.pt
            candidates = list(pt_path.glob("*.pt"))
            if not candidates:
                raise FileNotFoundError(f"No .pt file found in {pt_path}")
            pt_path = candidates[0]

        if not pt_path.exists():
            raise FileNotFoundError(f"Model checkpoint not found: {pt_path}")

        model = YOLO(str(pt_path))
        model.to("cpu")

        # Warmup to avoid timing the first JIT compilation
        dummy = np.zeros((self._input_size, self._input_size, 3), dtype=np.uint8)
        model.predict(dummy, imgsz=self._input_size, conf=self._candidate_conf,
                      device="cpu", verbose=False)

        class_map = {int(k): str(v) for k, v in model.names.items()}
        file_hash = _sha256(pt_path)

        self._model = model
        self._model_info = ModelInfo(
            name=pt_path.stem,
            runtime=_RUNTIME_PYTORCH,
            input_size=self._input_size,
            model_hash=file_hash,
            class_map=class_map,
        )

    def _load_openvino(self) -> None:
        """Load model via Ultralytics OpenVINO runtime from an exported directory.

        Ultralytics AutoBackend detects OpenVINO format by directory suffix '_openvino_model'.
        If the configured path does not end with that suffix, resolve it automatically.
        """
        from ultralytics import YOLO

        ov_dir = self._model_path

        # Resolve conventional 'models/openvino' alias to Ultralytics-required suffix
        if not ov_dir.exists():
            # Try canonical Ultralytics suffix alongside configured path
            parent = ov_dir.parent
            stem = ov_dir.stem
            candidate = parent / f"{stem}_openvino_model"
            if candidate.exists():
                ov_dir = candidate
            else:
                # Last fallback: look for any _openvino_model directory next to configured path
                siblings = list(parent.glob("*_openvino_model"))
                if siblings:
                    ov_dir = siblings[0]
                else:
                    raise FileNotFoundError(
                        f"OpenVINO model directory not found: {self._model_path}\n"
                        f"Expected directory ending in '_openvino_model'."
                    )

        xml_files = list(ov_dir.glob("*.xml"))
        if not xml_files:
            raise FileNotFoundError(f"No .xml file found in {ov_dir}")

        # Ultralytics detects OpenVINO by '_openvino_model' suffix in directory name
        model = YOLO(str(ov_dir))
        model.overrides["imgsz"] = self._input_size

        # Warmup
        dummy = np.zeros((self._input_size, self._input_size, 3), dtype=np.uint8)
        model.predict(dummy, imgsz=self._input_size, conf=self._candidate_conf,
                      device="cpu", verbose=False)

        class_map = {int(k): str(v) for k, v in model.names.items()}

        # Hash the .xml file as a stable artifact identifier
        xml_hash = _sha256(xml_files[0])

        self._model = model
        self._model_info = ModelInfo(
            name=xml_files[0].stem,
            runtime=_RUNTIME_OPENVINO,
            input_size=self._input_size,
            model_hash=xml_hash,
            class_map=class_map,
        )

    @property
    def model_info(self) -> Optional[ModelInfo]:
        return self._model_info

    @property
    def is_ready(self) -> bool:
        return self._model is not None and self._model_info is not None

    def predict(self, image_bgr: np.ndarray) -> PredictionResult:
        """Run inference on a BGR image; returns empty detections on bad input."""
        if image_bgr is None or image_bgr.size == 0:
            raise ValueError("predict() received an empty or None image")
        if image_bgr.ndim != 3 or image_bgr.shape[2] != 3:
            raise ValueError(f"Expected H×W×3 BGR image, got shape {image_bgr.shape}")
        if not self.is_ready:
            raise RuntimeError("Detector not ready — model failed to load")

        h, w = image_bgr.shape[:2]

        t_pre = time.perf_counter()
        # Ultralytics handles letterbox, RGB conversion, normalization internally
        t_inf_start = time.perf_counter()
        results = self._model.predict(
            image_bgr,
            imgsz=self._input_size,
            conf=self._candidate_conf,
            device="cpu",
            verbose=False,
        )
        t_inf_end = time.perf_counter()

        detections = []
        if results and results[0].boxes is not None:
            boxes = results[0].boxes
            for i in range(len(boxes)):
                x1, y1, x2, y2 = boxes.xyxy[i].tolist()
                x1, y1, x2, y2 = _clip_box(x1, y1, x2, y2, w, h)
                # Skip degenerate boxes after clipping
                if x2 <= x1 or y2 <= y1:
                    continue
                class_id = int(boxes.cls[i].item())
                conf = float(boxes.conf[i].item())
                class_name = self._model_info.class_map.get(class_id, f"class_{class_id}")
                detections.append(Detection(
                    class_id=class_id,
                    class_name=class_name,
                    x1=x1, y1=y1, x2=x2, y2=y2,
                    confidence_raw=conf,
                ))

        t_post = time.perf_counter()
        timing = InferenceTiming(
            preprocess_ms=(t_inf_start - t_pre) * 1000,
            model_ms=(t_inf_end - t_inf_start) * 1000,
            postprocess_ms=(t_post - t_inf_end) * 1000,
        )

        return PredictionResult(
            image_width=w,
            image_height=h,
            detections=detections,
            model_info=self._model_info,
            timing=timing,
        )

    def annotate(self, image_bgr: np.ndarray, result: PredictionResult) -> np.ndarray:
        """Draw boxes on a copy of image_bgr; never mutates the original."""
        annotated = image_bgr.copy()
        for det in result.detections:
            x1, y1, x2, y2 = int(det.x1), int(det.y1), int(det.x2), int(det.y2)
            cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 60, 220), 2)
            label = f"{det.class_name} {det.confidence_raw:.2f}"
            (lw, lh), baseline = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
            cv2.rectangle(annotated, (x1, y1 - lh - baseline - 4), (x1 + lw, y1), (0, 60, 220), -1)
            cv2.putText(annotated, label, (x1, y1 - baseline - 2),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
        return annotated
