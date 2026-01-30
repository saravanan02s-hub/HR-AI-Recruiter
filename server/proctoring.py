import cv2
import numpy as np
import base64
from io import BytesIO
from PIL import Image
import logging
from datetime import datetime

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Try to import MediaPipe
try:
    import mediapipe as mp
    MEDIAPIPE_AVAILABLE = True
    logger.info("✅ MediaPipe successfully imported")
except ImportError:
    MEDIAPIPE_AVAILABLE = False
    logger.warning("⚠️ MediaPipe not available, using OpenCV Haar Cascades as fallback")

# Try to import YOLOv8 for device detection
try:
    from ultralytics import YOLO
    YOLO_AVAILABLE = True
    logger.info("✅ YOLOv8 successfully imported")
except ImportError:
    YOLO_AVAILABLE = False
    logger.warning("⚠️ YOLOv8 not available, device detection will be limited")

class ProctorEngine:
    def __init__(self):
        """Initialize face detector with MediaPipe (preferred) or Haar Cascades (fallback)
        MediaPipe provides better accuracy and works efficiently on both CPU and GPU
        Also includes object detection for phones and electronic devices"""
        
        logger.info("🔧 Initializing ProctorEngine...")
        
        if MEDIAPIPE_AVAILABLE:
            try:
                self.mp_face_detection = mp.solutions.face_detection
                # model_selection: 0 for short-range (2m), 1 for full-range (5m)
                # min_detection_confidence: 0.5 is good balance
                self.face_detection = self.mp_face_detection.FaceDetection(
                    model_selection=1,
                    min_detection_confidence=0.5
                )
                self.use_mediapipe = True
                logger.info("✅ Using MediaPipe Face Detection (GPU-accelerated when available)")
            except Exception as e:
                logger.error(f"⚠️ MediaPipe initialization failed: {e}, using Haar Cascades", exc_info=True)
                self.use_mediapipe = False
                self.face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
                self.eye_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_eye.xml')
        else:
            self.use_mediapipe = False
            # Load Haar Cascade classifiers as fallback
            self.face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
            self.eye_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_eye.xml')
            logger.info("✅ Using OpenCV Haar Cascades for face detection")
            
            # Verify cascades loaded correctly
            if self.face_cascade.empty():
                logger.error("❌ ERROR: Face cascade failed to load!")
            if self.eye_cascade.empty():
                logger.error("❌ ERROR: Eye cascade failed to load!")
        
        # Initialize YOLOv8 for device detection
        self.yolo_model = None
        if YOLO_AVAILABLE:
            try:
                # Load YOLOv8 nano model (lightweight and fast)
                self.yolo_model = YOLO('yolov8n.pt')
                # Device classes: 67=cell phone, 63=laptop, 66=keyboard, 64=mouse, 65=remote
                self.device_classes = [63, 64, 65, 66, 67, 73, 74, 76]
                logger.info("✅ YOLOv8 device detection initialized")
            except Exception as e:
                logger.error(f"⚠️ YOLOv8 initialization failed: {e}", exc_info=True)
                self.yolo_model = None
        
        logger.info("🎯 ProctorEngine initialization complete")

    def analyze_frame(self, frame_path: str):
        """
        Analyzes a saved frame for proctoring events.
        Returns a list of detected events.
        """
        logger.info(f"📸 Analyzing frame: {frame_path}")
        
        try:
            img = cv2.imread(frame_path)
            if img is None:
                logger.error(f"❌ Failed to read frame: {frame_path}")
                return [{
                    "type": "error",
                    "confidence": 1.0,
                    "notes": "Failed to read frame file",
                    "severity": "error"
                }]

            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            faces = self.face_cascade.detectMultiScale(gray, 1.3, 5)
            
            events = []
            
            # 1. No Face
            if len(faces) == 0:
                logger.warning("⚠️ No face detected in frame")
                events.append({
                    "type": "no_face",
                    "confidence": 1.0,
                    "notes": "No face detected in frame",
                    "severity": "critical"
                })
            
            # 2. Multiple Faces
            elif len(faces) > 1:
                logger.warning(f"⚠️ Multiple faces detected: {len(faces)}")
                events.append({
                    "type": "multi_face",
                    "confidence": 0.9,
                    "notes": f"Detected {len(faces)} faces",
                    "severity": "critical"
                })
                
            # 3. Eyes (if face detected)
            # This is a bit rough for static frames without calibration, but we can try
            for (x, y, w, h) in faces:
                roi_gray = gray[y:y+h, x:x+w]
                eyes = self.eye_cascade.detectMultiScale(roi_gray)
                if len(eyes) == 0:
                    # Could be looking away or closed
                    logger.info("👁️ Eyes not clearly visible")
                    events.append({
                        "type": "eyes_off",
                        "confidence": 0.6,
                        "notes": "Eyes not clearly visible",
                        "severity": "warning"
                    })
                    
            # 4. Low Light (Brightness)
            hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
            brightness = hsv[..., 2].mean()
            if brightness < 50:
                logger.info(f"💡 Low brightness detected: {int(brightness)}")
                events.append({
                    "type": "low_light",
                    "confidence": 0.9,
                    "notes": f"Low brightness detected ({int(brightness)})",
                    "severity": "warning"
                })
            
            logger.info(f"✅ Frame analysis complete: {len(events)} events detected")
            return events
            
        except Exception as e:
            logger.error(f"❌ Error analyzing frame {frame_path}: {e}", exc_info=True)
            return [{
                "type": "error",
                "confidence": 1.0,
                "notes": f"Frame analysis error: {str(e)}",
                "severity": "error"
            }]

    def _detect_phone_or_device(self, frame_bgr, gray, faces):
        """Use YOLOv8 if available to detect handheld/electronic devices.
        Fallback to contour heuristics otherwise.
        Returns: (device_detected: bool, device_boxes: List[(x,y,w,h)])"""
        logger.debug("🔍 Starting device detection...")
        
        try:
            h, w = gray.shape[:2]
            device_items = []
            
            if self.yolo_model is not None:
                logger.debug("Using YOLOv8 for device detection")
                # YOLO expects RGB
                frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
                results = self.yolo_model.predict(frame_rgb, conf=0.35, imgsz=640, verbose=False)
                
                for r in results:
                    if r.boxes is None:
                        continue
                    for b in r.boxes:
                        cls_id = int(b.cls.item()) if hasattr(b.cls, 'item') else int(b.cls)
                        conf = float(b.conf.item()) if hasattr(b.conf, 'item') else float(b.conf)
                        
                        # Check if class is in our device list
                        if cls_id in self.device_classes:
                            box = b.xyxy[0].cpu().numpy() if hasattr(b.xyxy[0], 'cpu') else b.xyxy[0]
                            x1, y1, x2, y2 = map(int, box)
                            bw, bh = max(0, x2 - x1), max(0, y2 - y1)
                            
                            # Filter small/huge detections
                            area = bw * bh
                            if area < max(1000, int(0.01 * w * h)) or area > int(0.6 * w * h):
                                continue
                            
                            device_items.append((x1, y1, bw, bh, conf))
                
                # Simple NMS
                kept = []
                for item in sorted(device_items, key=lambda t: t[4], reverse=True):
                    x, y, bw, bh, score = item
                    keep = True
                    for kx, ky, kw, kh, _ in kept:
                        xi1 = max(x, kx)
                        yi1 = max(y, ky)
                        xi2 = min(x+bw, kx+kw)
                        yi2 = min(y+bh, ky+kh)
                        inter = max(0, xi2 - xi1) * max(0, yi2 - yi1)
                        if inter > 0:
                            union = bw*bh + kw*kh - inter + 1e-6
                            if inter/union > 0.35:
                                keep = False
                                break
                    if keep:
                        kept.append(item)
                
                device_items = kept[:3]
                if len(device_items) > 0:
                    logger.info(f"📱 YOLOv8 detected {len(device_items)} device(s)")
                return (len(device_items) > 0, [(x, y, bw, bh) for (x, y, bw, bh, _) in device_items])
            
            # Fallback: Heuristic contour detection
            logger.debug("Using fallback contour detection for devices")
            edges = cv2.Canny(gray, 100, 200)
            kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
            edges = cv2.dilate(edges, kernel, iterations=1)
            contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            
            device_boxes = []
            min_area = max(3000, int(0.03 * w * h))
            max_area = int(0.4 * w * h)
            
            for cnt in contours:
                x, y, cw, ch = cv2.boundingRect(cnt)
                area = cw * ch
                if area < min_area or area > max_area:
                    continue
                
                aspect = cw / float(ch + 1e-6)
                is_phone_aspect = (0.45 <= aspect <= 0.65) or (1.5 <= aspect <= 2.2)
                if not is_phone_aspect:
                    continue
                
                epsilon = 0.015 * cv2.arcLength(cnt, True)
                approx = cv2.approxPolyDP(cnt, epsilon, True)
                if len(approx) < 4 or len(approx) > 6:
                    continue
                
                # Require some overlap with face
                x1, y1, x2, y2 = x, y, x+cw, y+ch
                for fx, fy, fw, fh in faces:
                    xi1 = max(x1, fx)
                    yi1 = max(y1, fy)
                    xi2 = min(x2, fx+fw)
                    yi2 = min(y2, fy+fh)
                    inter = max(0, xi2 - xi1) * max(0, yi2 - yi1)
                    if inter > 0.1 * (fw*fh):
                        device_boxes.append((x, y, cw, ch))
                        break
            
            if len(device_boxes) > 2:
                device_boxes = sorted(device_boxes, key=lambda b: b[2] * b[3], reverse=True)[:2]
            
            if len(device_boxes) > 0:
                logger.info(f"📱 Fallback detection found {len(device_boxes)} device(s)")
            
            return (len(device_boxes) > 0, device_boxes)
            
        except Exception as e:
            logger.error(f"❌ Device detection error: {e}", exc_info=True)
            return (False, [])
    
    def analyze_base64_frame(self, base64_str: str):
        """
        Comprehensive frame analysis for proctoring using MediaPipe/YOLO or Haar Cascades.
        Returns events for: face detection, eye tracking, multiple faces, phone detection
        """
        logger.info("🔍 Starting base64 frame analysis...")
        analysis_start = datetime.now()
        
        try:
            # Decode base64 image
            if "," in base64_str:
                base64_str = base64_str.split(",")[1]
            
            # Decode to PIL Image first
            img_bytes = base64.b64decode(base64_str)
            img = Image.open(BytesIO(img_bytes))
            logger.debug(f"📷 Image decoded: {img.size}")
            
            # Convert to numpy array
            frame = np.array(img)
            
            # Get image dimensions
            img_height, img_width = frame.shape[:2]
            logger.debug(f"📐 Frame dimensions: {img_width}x{img_height}")
            
            # Convert RGB to BGR for OpenCV
            if len(frame.shape) == 3 and frame.shape[2] == 3:
                frame_bgr = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
            else:
                frame_bgr = frame
            
            # Convert to grayscale
            gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
            
            events = []
            faces = []
            confidences = []
            
            # 1. Face Detection using MediaPipe or Haar Cascades
            if self.use_mediapipe:
                # MediaPipe expects RGB format
                frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
                results = self.face_detection.process(frame_rgb)
                
                if results.detections:
                    for detection in results.detections:
                        # Get bounding box in relative coordinates
                        bboxC = detection.location_data.relative_bounding_box
                        # Convert to absolute pixel coordinates
                        x = int(bboxC.xmin * img_width)
                        y = int(bboxC.ymin * img_height)
                        w = int(bboxC.width * img_width)
                        h = int(bboxC.height * img_height)
                        
                        # Ensure coordinates are within image bounds
                        x = max(0, x)
                        y = max(0, y)
                        w = min(w, img_width - x)
                        h = min(h, img_height - y)
                        
                        faces.append((x, y, w, h))
                        confidences.append(detection.score[0])
            else:
                # Use Haar Cascades as fallback
                detected_faces = self.face_cascade.detectMultiScale(
                    gray,
                    scaleFactor=1.1,
                    minNeighbors=5,
                    minSize=(30, 30)
                )
                faces = list(detected_faces)
                confidences = [1.0] * len(faces)
            
            face_detected = len(faces) > 0
            eyes_detected = False
            
            # 2. Analyze face detection results
            if len(faces) == 0:
                # No face detected - CRITICAL
                logger.warning("⚠️ CRITICAL: No face detected in frame")
                events.append({
                    "type": "no_face",
                    "confidence": 1.0,
                    "notes": "No face detected",
                    "severity": "critical"
                })
            elif len(faces) > 1:
                # Multiple faces detected - CRITICAL
                logger.warning(f"⚠️ CRITICAL: Multiple faces detected ({len(faces)} faces)")
                events.append({
                    "type": "multi_face",
                    "confidence": 0.95,
                    "notes": f"Multiple faces detected ({len(faces)} faces)",
                    "severity": "critical"
                })
                face_detected = True
            else:
                logger.info("✅ Single face detected")
                # Single face detected - check for eyes
                face_detected = True
                (x, y, w, h) = faces[0]
                roi_gray = gray[y:y+h, x:x+w]
                
                # Eye Detection (only with Haar Cascades)
                if not self.use_mediapipe:
                    eyes = self.eye_cascade.detectMultiScale(
                        roi_gray,
                        scaleFactor=1.1,
                        minNeighbors=10,
                        minSize=(15, 15)
                    )
                    
                    if len(eyes) >= 2:
                        eyes_detected = True
                        logger.info("👁️ Both eyes detected")
                    elif len(eyes) == 1:
                        logger.warning("⚠️ Only one eye detected")
                        events.append({
                            "type": "eyes_partial",
                            "confidence": 0.7,
                            "notes": "Only one eye detected",
                            "severity": "warning"
                        })
                        eyes_detected = False
                    else:
                        logger.warning("⚠️ CRITICAL: No eyes detected")
                        events.append({
                            "type": "no_eyes",
                            "confidence": 0.9,
                            "notes": "No eyes detected",
                            "severity": "critical"
                        })
                        eyes_detected = False
                else:
                    # With MediaPipe, assume eyes are detected if face is detected
                    eyes_detected = True
                    logger.debug("👁️ Eyes assumed detected (MediaPipe)")
            
            # 3. Device Detection
            device_detected, device_boxes = self._detect_phone_or_device(frame_bgr, gray, faces)
            
            if device_detected:
                logger.warning(f"⚠️ CRITICAL: Electronic device detected ({len(device_boxes)} device(s))")
                events.append({
                    "type": "device_detected",
                    "confidence": 0.8,
                    "notes": f"Electronic device detected ({len(device_boxes)} device(s))",
                    "severity": "critical"
                })
            
            # 4. Brightness check
            brightness = gray.mean()
            if brightness < 50:
                logger.info(f"💡 Low brightness detected: {int(brightness)}")
                events.append({
                    "type": "low_light",
                    "confidence": 0.9,
                    "notes": f"Low brightness ({int(brightness)})",
                    "severity": "warning"
                })
            
            # Add status summary if no issues
            if len(events) == 0:
                logger.info("✅ All proctoring checks passed")
                events.append({
                    "type": "all_clear",
                    "confidence": 1.0,
                    "notes": "All checks passed",
                    "severity": "info",
                    "face_detected": True,
                    "eyes_detected": True,
                    "device_detected": False
                })
            else:
                # Add detection status to all events
                for event in events:
                    event["face_detected"] = face_detected
                    event["eyes_detected"] = eyes_detected
                    event["device_detected"] = device_detected
            
            analysis_duration = (datetime.now() - analysis_start).total_seconds()
            logger.info(f"✅ Frame analysis complete in {analysis_duration:.2f}s: {len(events)} event(s) detected")
            
            # Log summary of detected events
            if events:
                event_summary = ", ".join([f"{e['type']}({e.get('severity', 'unknown')})" for e in events])
                logger.info(f"📊 Event summary: {event_summary}")
            
            return events
            
        except Exception as e:
            logger.error(f"❌ Critical error analyzing frame: {e}", exc_info=True)
            return [{
                "type": "error",
                "confidence": 1.0,
                "notes": f"Analysis error: {str(e)}",
                "severity": "error"
            }]
    
    def generate_proctoring_summary(self, interview_id: int, events: list) -> dict:
        """
        Generate a comprehensive proctoring summary report for an interview.
        
        Args:
            interview_id: The interview ID
            events: List of proctoring events
            
        Returns:
            Dictionary containing summary statistics and analysis
        """
        logger.info(f"📊 Generating proctoring summary for interview {interview_id}")
        
        try:
            # Count events by type
            event_counts = {}
            critical_events = []
            warning_events = []
            
            for event in events:
                event_type = event.get('event_type', 'unknown')
                severity = event.get('severity', 'unknown')
                
                # Count by type
                event_counts[event_type] = event_counts.get(event_type, 0) + 1
                
                # Categorize by severity
                if severity == 'critical':
                    critical_events.append(event)
                elif severity == 'warning':
                    warning_events.append(event)
            
            # Calculate statistics
            total_events = len(events)
            critical_count = len(critical_events)
            warning_count = len(warning_events)
            
            # Determine overall status
            if critical_count >= 3:
                overall_status = "TERMINATED"
                status_reason = f"Interview terminated due to {critical_count} critical violations"
            elif critical_count > 0:
                overall_status = "VIOLATIONS_DETECTED"
                status_reason = f"{critical_count} critical violation(s) detected"
            elif warning_count > 0:
                overall_status = "WARNINGS_DETECTED"
                status_reason = f"{warning_count} warning(s) detected"
            else:
                overall_status = "CLEAN"
                status_reason = "No violations detected"
            
            summary = {
                "interview_id": interview_id,
                "total_events": total_events,
                "critical_count": critical_count,
                "warning_count": warning_count,
                "event_counts": event_counts,
                "overall_status": overall_status,
                "status_reason": status_reason,
                "critical_events": critical_events[:5],  # Top 5 critical events
                "warning_events": warning_events[:5]     # Top 5 warnings
            }
            
            logger.info(f"✅ Proctoring summary generated: {overall_status} - {status_reason}")
            logger.info(f"📈 Statistics: {total_events} total, {critical_count} critical, {warning_count} warnings")
            
            return summary
            
        except Exception as e:
            logger.error(f"❌ Error generating proctoring summary: {e}", exc_info=True)
            return {
                "interview_id": interview_id,
                "error": str(e),
                "overall_status": "ERROR",
                "status_reason": "Failed to generate summary"
            }
