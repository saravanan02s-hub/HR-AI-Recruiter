from ultralytics import YOLO
import cv2
import numpy as np
import base64
import os

class YOLOProctoring:
    def __init__(self):
        try:
            self.model = YOLO('yolov8n.pt')
            print(" YOLO model loaded successfully")
        except Exception as e:
            print(f" YOLO model load failed: {e}")
            self.model = None

    def analyze_frame(self, frame_base64):
        if not self.model:
            return []

        try:
            # Decode base64 image
            if ',' in frame_base64:
                img_data = base64.b64decode(frame_base64.split(',')[1])
            else:
                img_data = base64.b64decode(frame_base64)

            nparr = np.frombuffer(img_data, np.uint8)
            frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

            if frame is None:
                return []

            # Run YOLO detection
            results = self.model(frame, verbose=False)
            

            violations = []
            person_count = 0
            phone_detected = False
            laptop_detected = False

            for result in results:
                if result.boxes is not None:
                    for box in result.boxes:
                        class_id = int(box.cls[0])
                        class_name = self.model.names[class_id]
                        confidence = float(box.conf[0])

                        if class_name == 'person' and confidence > 0.5:
                            person_count += 1
                        elif class_name == 'cell phone' and confidence > 0.5:
                            phone_detected = True
                        elif class_name == 'laptop' and confidence > 0.4:
                            laptop_detected = True

            # Check violations
            if person_count == 0:
                violations.append({
                    'type': 'no_face',
                    'severity': 'warning',
                    'confidence': 1.0,
                    'notes': 'No person detected in frame'
                })
            elif person_count > 1:
                violations.append({
                    'type': 'multi_face',
                    'severity': 'critical',
                    'confidence': 1.0,
                    'notes': f'{person_count} people detected'
                })

            if phone_detected:
                violations.append({
                    'type': 'device_detected',
                    'severity': 'critical',
                    'confidence': 1.0,
                    'notes': 'Mobile phone detected'
                })

            if laptop_detected:
                violations.append({
                    'type': 'device_detected',
                    'severity': 'warning',
                    'confidence': 1.0,
                    'notes': 'Laptop detected'
                })

            return violations

        except Exception as e:
            print(f"YOLO analysis error: {e}")
            return []