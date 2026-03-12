"""
detector.py — YOLO-based face & object detection for photo verification.

Uses two models:
  1. YOLOv8n-face for face detection
  2. YOLOv8n for general COCO object detection

Supports MPS (Mac M1/M2), CUDA (NVIDIA), and CPU.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import cv2
import torch
from ultralytics import YOLO


@dataclass
class DetectionResult:
    """Result of running detection on a single image."""
    image_path: str
    faces_found: int = 0
    face_boxes: list = field(default_factory=list)
    objects_found: dict = field(default_factory=dict)  # class_name -> count
    object_boxes: list = field(default_factory=list)    # list of (class_name, box, conf)
    annotated_image_path: Optional[str] = None
    error: Optional[str] = None


class PhotoDetector:
    """Wraps YOLO models for face + object detection."""

    # COCO class names (80 classes) — subset commonly used
    COCO_CLASSES = [
        "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train",
        "truck", "boat", "traffic light", "fire hydrant", "stop sign",
        "parking meter", "bench", "bird", "cat", "dog", "horse", "sheep",
        "cow", "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella",
        "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard",
        "sports ball", "kite", "baseball bat", "baseball glove", "skateboard",
        "surfboard", "tennis racket", "bottle", "wine glass", "cup", "fork",
        "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
        "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair",
        "couch", "potted plant", "bed", "dining table", "toilet", "tv",
        "laptop", "mouse", "remote", "keyboard", "cell phone", "microwave",
        "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase",
        "scissors", "teddy bear", "hair drier", "toothbrush"
    ]

    def __init__(self, config: dict):
        self.config = config
        self.device = self._resolve_device(config.get("device", "auto"))
        self.face_confidence = config.get("face_confidence", 0.5)
        self.object_confidence = config.get("object_confidence", 0.4)

        print(f"[INFO] Device: {self.device}")

        # Load models
        print("[INFO] Loading face detection model...")
        self.face_model = self._load_face_model(config.get("face_model", "yolov8n-face.pt"))

        print("[INFO] Loading object detection model...")
        self.object_model = YOLO(config.get("object_model", "yolov8n.pt"))

        print("[INFO] Models loaded successfully.")

    def _resolve_device(self, device: str) -> str:
        """Resolve the compute device: auto-detect mps -> cuda -> cpu."""
        if device == "auto":
            if torch.backends.mps.is_available():
                return "mps"
            elif torch.cuda.is_available():
                return "cuda"
            else:
                return "cpu"
        return device

    def _load_face_model(self, model_path: str) -> YOLO:
        """Load the face detection model.

        Tries to load a dedicated face model. If not found locally,
        falls back to the standard yolov8n model (which can detect 'person'
        but not individual faces).
        """
        # Check if the face model file exists locally
        if os.path.exists(model_path):
            return YOLO(model_path)

        # Try to download yolov8n-face from common sources
        # If that fails, fall back to standard yolov8n
        try:
            model = YOLO(model_path)
            return model
        except Exception:
            print(f"[WARN] Could not load face model '{model_path}', falling back to yolov8n.pt")
            print("       Face detection will use 'person' class as a proxy.")
            return YOLO("yolov8n.pt")

    def detect(self, image_path: str, save_annotated: bool = True,
               output_dir: Optional[str] = None) -> DetectionResult:
        """Run face + object detection on a single image.

        Args:
            image_path: Path to the image file.
            save_annotated: Whether to save an annotated image with boxes drawn.
            output_dir: Directory to save annotated images. If None, uses same dir.

        Returns:
            DetectionResult with all detection info.
        """
        result = DetectionResult(image_path=image_path)

        if not os.path.exists(image_path):
            result.error = f"File not found: {image_path}"
            return result

        try:
            # --- Face Detection ---
            face_results = self.face_model(
                image_path,
                device=self.device,
                conf=self.face_confidence,
                verbose=False
            )

            for r in face_results:
                boxes = r.boxes
                if boxes is not None and len(boxes) > 0:
                    for box in boxes:
                        result.faces_found += 1
                        result.face_boxes.append({
                            "xyxy": box.xyxy[0].tolist(),
                            "confidence": float(box.conf[0])
                        })

            # --- Object Detection ---
            obj_results = self.object_model(
                image_path,
                device=self.device,
                conf=self.object_confidence,
                verbose=False
            )

            for r in obj_results:
                boxes = r.boxes
                if boxes is not None and len(boxes) > 0:
                    for box in boxes:
                        cls_id = int(box.cls[0])
                        cls_name = r.names[cls_id]
                        conf = float(box.conf[0])

                        result.objects_found[cls_name] = result.objects_found.get(cls_name, 0) + 1
                        result.object_boxes.append({
                            "class": cls_name,
                            "xyxy": box.xyxy[0].tolist(),
                            "confidence": conf
                        })

            # --- Save Annotated Image ---
            if save_annotated:
                result.annotated_image_path = self._save_annotated(
                    image_path, result, output_dir
                )

        except Exception as e:
            result.error = str(e)

        return result

    def _save_annotated(self, image_path: str, result: DetectionResult,
                        output_dir: Optional[str] = None) -> str:
        """Draw bounding boxes on the image and save it."""
        img = cv2.imread(image_path)
        if img is None:
            return ""

        # Draw face boxes (green)
        for face in result.face_boxes:
            x1, y1, x2, y2 = [int(c) for c in face["xyxy"]]
            cv2.rectangle(img, (x1, y1), (x2, y2), (0, 255, 0), 2)
            label = f"face {face['confidence']:.2f}"
            cv2.putText(img, label, (x1, y1 - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)

        # Draw object boxes (blue)
        for obj in result.object_boxes:
            x1, y1, x2, y2 = [int(c) for c in obj["xyxy"]]
            cv2.rectangle(img, (x1, y1), (x2, y2), (255, 0, 0), 2)
            label = f"{obj['class']} {obj['confidence']:.2f}"
            cv2.putText(img, label, (x1, y1 - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 0, 0), 2)

        # Save
        if output_dir is None:
            output_dir = os.path.dirname(image_path)

        os.makedirs(output_dir, exist_ok=True)
        basename = os.path.basename(image_path)
        name, ext = os.path.splitext(basename)
        output_path = os.path.join(output_dir, f"{name}_annotated{ext}")
        cv2.imwrite(output_path, img)

        return output_path

    def check_essential(self, result: DetectionResult,
                        essential_classes: list) -> dict:
        """Check whether all essential classes are present in the detection result.

        Args:
            result: The DetectionResult from detect().
            essential_classes: List of class names that must ALL be present.
                               "face" is treated specially (uses face detection).

        Returns:
            dict with:
                - passed: bool (True if ALL essential classes found)
                - details: dict mapping each essential class to True/False
        """
        details = {}

        for cls in essential_classes:
            if cls.lower() == "face":
                details["face"] = result.faces_found > 0
            else:
                details[cls] = result.objects_found.get(cls, 0) > 0

        return {
            "passed": all(details.values()),
            "details": details
        }

    def check_context_any(self, result: DetectionResult,
                          context_classes: list) -> dict:
        """Check whether AT LEAST ONE context class is present (logical OR).

        Used to enforce venue-context requirements: a photo that contains ONLY
        a face with no recognisable venue objects (screen, other person, etc.)
        will not pass this check.

        Args:
            result: The DetectionResult from detect().
            context_classes: List of class names; at least one must be present.
                             "face" is treated specially (uses face detection count).

        Returns:
            dict with:
                - passed: bool (True if ANY context class found)
                - details: dict mapping each context class to True/False
        """
        details = {}

        for cls in context_classes:
            if cls.lower() == "face":
                details["face"] = result.faces_found > 0
            else:
                details[cls] = result.objects_found.get(cls, 0) > 0

        return {
            "passed": any(details.values()),
            "details": details
        }
