import cv2
import json
import os
import sys
import time
import requests
import numpy as np
from datetime import datetime, timedelta

# Import ultralytics YOLO for object detection & tracking
try:
    from ultralytics import YOLO
except ImportError:
    # Fallback placeholder to allow code inspection even if ultralytics is not installed yet
    YOLO = None

# API Endpoint for ingesting events
API_URL = os.environ.get("API_URL", "http://localhost:8000")

class TrackingPipeline:
    def __init__(self, store_id: str, layout_path: str, model_name: str = "yolov8n.pt"):
        self.store_id = store_id
        self.layout = self.load_layout(layout_path)
        self.model = YOLO(model_name) if YOLO else None
        
        # Track states
        self.active_visitors = {}  # visitor_id -> { "last_seen": timestamp, "current_zone": zone_id, "zone_enter_time": timestamp, "is_staff": bool }
        self.reid_cache = {}       # visitor_id -> { "exit_time": timestamp, "embeddings": np.array }
        self.staff_uniform_color = self.layout.get("staff_uniform_hsv", [100, 150, 150]) # HSV threshold center

    def load_layout(self, path):
        if os.path.exists(path):
            with open(path, "r") as f:
                data = json.load(f)
                return data.get(self.store_id, {})
        return {}

    def is_inside_polygon(self, point, polygon_pts):
        # polygon_pts: list of [x, y] coordinates
        poly = np.array(polygon_pts, dtype=np.int32)
        dist = cv2.pointPolygonTest(poly, (float(point[0]), float(point[1])), False)
        return dist >= 0

    def classify_staff(self, frame, bbox):
        # Crop upper torso (top 30% of bounding box)
        x1, y1, x2, y2 = map(int, bbox)
        h = y2 - y1
        torso_y2 = y1 + int(h * 0.3)
        crop = frame[y1:torso_y2, x1:x2]
        
        if crop.size == 0:
            return False
            
        # Convert to HSV and extract average color
        hsv_crop = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        avg_hsv = cv2.mean(hsv_crop)[:3]
        
        # Check distance to staff uniform color profile
        dist = np.linalg.norm(np.array(avg_hsv) - np.array(self.staff_uniform_color))
        # Threshold: if average HSV is close to the uniform profile, classify as staff
        return dist < 40.0

    def check_reid_match(self, new_visitor_id, current_time):
        # Look for recently exited visitor IDs within 15 minutes of current_time
        # In a real environment, we would compare OSNet feature embeddings
        expired_ids = []
        matched_id = None

        for vid, data in self.reid_cache.items():
            exit_time = data["exit_time"]
            if current_time - exit_time > timedelta(minutes=15):
                expired_ids.append(vid)
                continue
                
            # Simulated embedding match (e.g. if the tracking IDs are generated sequentially by ByteTrack,
            # we could evaluate spatial overlap or features. Here, we simulate a match threshold).
            # If matched:
            # matched_id = vid
            # break
            
        for vid in expired_ids:
            del self.reid_cache[vid]
            
        return matched_id

    def emit_event(self, event_type, visitor_id, camera_id, zone_id=None, dwell_time=None, is_staff=False, confidence=1.0):
        event = {
            "event_id": f"evt_{int(time.time() * 1000)}_{visitor_id}",
            "store_id": self.store_id,
            "camera_id": camera_id,
            "visitor_id": visitor_id,
            "event_type": event_type,
            "timestamp": datetime.now().isoformat(),
            "zone_id": zone_id,
            "dwell_time": dwell_time,
            "is_staff": is_staff,
            "confidence": confidence,
            "metadata": {}
        }
        
        try:
            r = requests.post(f"{API_URL}/events/ingest", json=event, timeout=2)
            if r.status_code == 201:
                print(f"Emitted {event_type} event for visitor {visitor_id} (Staff: {is_staff})")
            else:
                print(f"Failed to emit event: {r.status_code} {r.text}")
        except Exception as e:
            print(f"Network error emitting event: {e}")

    def process_video(self, video_path, camera_id):
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            print(f"Error: Unable to open video {video_path}")
            return

        frame_count = 0
        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break
            
            frame_count += 1
            current_time = datetime.now()

            # Skip frames to run detection at e.g. 5 FPS to optimize CPU
            if frame_count % 5 != 0:
                continue

            if not self.model:
                # Mock pipeline loop for testing setup without YOLO weights
                time.sleep(0.05)
                continue

            # Run tracking
            results = self.model.track(frame, persist=True, tracker="bytetrack.yaml", verbose=False)
            
            if not results or not results[0].boxes:
                continue

            boxes = results[0].boxes.xyxy.cpu().numpy()
            track_ids = results[0].boxes.id.cpu().numpy() if results[0].boxes.id is not None else []
            confidences = results[0].boxes.conf.cpu().numpy()

            detected_this_frame = set()

            for bbox, tid, conf in zip(boxes, track_ids, confidences):
                visitor_id = f"vis_{int(tid)}"
                detected_this_frame.add(visitor_id)

                # Determine coordinates of the person (bottom-center)
                x1, y1, x2, y2 = bbox
                foot_point = [(x1 + x2) / 2, y2]

                # Identify which zone they are currently inside
                current_zone = None
                for zone_id, zone_pts in self.layout.get("zones", {}).items():
                    if self.is_inside_polygon(foot_point, zone_pts):
                        current_zone = zone_id
                        break

                # 1. New track detected
                if visitor_id not in self.active_visitors:
                    # Check ReID match to handle re-entries
                    matched_visitor_id = self.check_reid_match(visitor_id, current_time)
                    if matched_visitor_id:
                        # Re-use matched visitor ID and delete from exit cache
                        print(f"ReID match: Reused visitor ID {matched_visitor_id} (originally tracker ID {visitor_id})")
                        visitor_id = matched_visitor_id
                        if visitor_id in self.reid_cache:
                            del self.reid_cache[visitor_id]
                            
                        # Emit REENTRY event
                        self.emit_event("REENTRY", visitor_id, camera_id)
                    else:
                        # Classify staff status
                        is_staff = self.classify_staff(frame, bbox)
                        # Emit ENTRY event
                        self.emit_event("ENTRY", visitor_id, camera_id, is_staff=is_staff, confidence=float(conf))

                    self.active_visitors[visitor_id] = {
                        "last_seen": current_time,
                        "current_zone": current_zone,
                        "zone_enter_time": current_time if current_zone else None,
                        "is_staff": is_staff if not matched_visitor_id else self.active_visitors[visitor_id]["is_staff"]
                    }
                    
                    if current_zone:
                        self.emit_event("ZONE_ENTER", visitor_id, camera_id, zone_id=current_zone, is_staff=is_staff)

                # 2. Existing track
                else:
                    v_state = self.active_visitors[visitor_id]
                    v_state["last_seen"] = current_time
                    is_staff = v_state["is_staff"]

                    # Zone transition check
                    old_zone = v_state["current_zone"]
                    if current_zone != old_zone:
                        if old_zone:
                            # Left old zone
                            self.emit_event("ZONE_EXIT", visitor_id, camera_id, zone_id=old_zone, is_staff=is_staff)
                            if v_state["zone_enter_time"]:
                                dwell = (current_time - v_state["zone_enter_time"]).total_seconds()
                                self.emit_event("ZONE_DWELL", visitor_id, camera_id, zone_id=old_zone, dwell_time=dwell, is_staff=is_staff)
                                
                        if current_zone:
                            # Entered new zone
                            self.emit_event("ZONE_ENTER", visitor_id, camera_id, zone_id=current_zone, is_staff=is_staff)
                            v_state["zone_enter_time"] = current_time
                        else:
                            v_state["zone_enter_time"] = None

                        v_state["current_zone"] = current_zone

            # 3. Clean up disappeared tracks (not seen in the last 5 seconds)
            disappeared = []
            for vid, state in self.active_visitors.items():
                if current_time - state["last_seen"] > timedelta(seconds=5):
                    disappeared.append(vid)

            for vid in disappeared:
                state = self.active_visitors[vid]
                is_staff = state["is_staff"]
                
                # Close active zone
                if state["current_zone"]:
                    self.emit_event("ZONE_EXIT", vid, camera_id, zone_id=state["current_zone"], is_staff=is_staff)
                    if state["zone_enter_time"]:
                        dwell = (current_time - state["zone_enter_time"]).total_seconds()
                        self.emit_event("ZONE_DWELL", vid, camera_id, zone_id=state["current_zone"], dwell_time=dwell, is_staff=is_staff)
                
                # Emit EXIT event
                self.emit_event("EXIT", vid, camera_id, is_staff=is_staff)
                
                # Cache ReID features and exit time
                self.reid_cache[vid] = {
                    "exit_time": current_time,
                    "embeddings": np.zeros(128)  # Placeholder ReID embedding
                }
                del self.active_visitors[vid]

        cap.release()
        print(f"Finished processing video clip: {video_path}")

if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("Usage: python run_pipeline.py <store_id> <video_path> <camera_id> [layout_path]")
        sys.exit(1)
        
    store = sys.argv[1]
    video = sys.argv[2]
    cam = sys.argv[3]
    layout = sys.argv[4] if len(sys.argv) > 4 else "store_layout.json"
    
    pipeline = TrackingPipeline(store, layout)
    pipeline.process_video(video, cam)
