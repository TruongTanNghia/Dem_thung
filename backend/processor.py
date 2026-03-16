import cv2
import numpy as np
import torch
from torchvision.ops import nms
from ultralytics import YOLO
from pathlib import Path
import base64
import json

# Đường dẫn mô hình mặc định
MODEL_PATH = Path(__file__).parent.parent / "models" / "best3.pt"

_model = None

def get_model():
    global _model
    if _model is None:
        _model = YOLO(str(MODEL_PATH))
    return _model


processing_status = {}


def _apply_strict_nms(xyxys_np, confs_list, nms_iou=0.15):
    """NMS lần 2: loại box trùng triệt để."""
    if len(xyxys_np) == 0:
        return np.array([]), []
    
    boxes_tensor = torch.tensor(xyxys_np, dtype=torch.float32)
    scores_tensor = torch.tensor(confs_list, dtype=torch.float32)
    
    keep_indices = nms(boxes_tensor, scores_tensor, nms_iou)
    keep_indices = keep_indices.cpu().numpy().tolist()
    
    return xyxys_np[keep_indices], [confs_list[i] for i in keep_indices]


class PositionBasedCounter:
    """
    Đếm thùng dựa trên VỊ TRÍ thay vì tracking ID.
    
    KHÔNG dùng tracking ID vì tracker hay mất/đổi ID → đếm sai.
    
    Logic:
    1. Baseline (N frame đầu): ghi nhận vị trí tâm tất cả thùng đã có sẵn
    2. Sau baseline: nếu phát hiện 1 thùng ở vị trí MỚI (xa tất cả vị trí đã biết),
       đó là thùng mới → tăng đếm
    3. Nếu thùng ở vị trí CŨ (gần vị trí đã biết) → không đếm lại
    
    Cách này không bị ảnh hưởng bởi tracking ID thay đổi.
    """
    
    BASELINE_FRAMES = 20
    POSITION_MATCH_RADIUS = 0.35  # Tỉ lệ so với kích thước box: 2 tâm cách < 35% box size = cùng 1 thùng
    NEW_CONFIRM_FRAMES = 8        # Phải thấy liên tiếp 8 frame mới tính là thùng mới thật
    
    def __init__(self):
        # Giai đoạn baseline
        self.baseline_positions = []   # List of (cx, cy, w, h) — vị trí thùng ban đầu
        self.baseline_frame_count = 0
        self.baseline_established = False
        self.baseline_accumulator = []  # Tích lũy tất cả box trong giai đoạn baseline
        
        # Giai đoạn đếm
        self.known_positions = []     # Tất cả vị trí đã biết (baseline + new confirmed)
        self.new_candidates = {}      # key: position_id -> {"pos": (cx,cy,w,h), "count": int, "confirmed": bool}
        self.next_candidate_id = 0
        self.confirmed_new_count = 0
        
        self.current_frame = 0
    
    def _is_near_known(self, cx, cy, w, h):
        """Kiểm tra vị trí (cx,cy) có gần vị trí đã biết nào không."""
        size = max(w, h)
        for (kx, ky, kw, kh) in self.known_positions:
            k_size = max(kw, kh)
            ref_size = min(size, k_size)
            dist = ((cx - kx) ** 2 + (cy - ky) ** 2) ** 0.5
            if dist < self.POSITION_MATCH_RADIUS * ref_size:
                return True
        return False
    
    def _is_near_candidate(self, cx, cy, w, h):
        """Tìm candidate gần nhất, trả về id hoặc None."""
        size = max(w, h)
        best_id = None
        best_dist = float('inf')
        for cid, info in self.new_candidates.items():
            pcx, pcy, pw, ph = info["pos"]
            p_size = max(pw, ph)
            ref_size = min(size, p_size)
            dist = ((cx - pcx) ** 2 + (cy - pcy) ** 2) ** 0.5
            if dist < self.POSITION_MATCH_RADIUS * ref_size and dist < best_dist:
                best_dist = dist
                best_id = cid
        return best_id
    
    def _cluster_baseline(self):
        """Gom các box tích lũy trong baseline thành các vị trí unique."""
        if not self.baseline_accumulator:
            return
        
        # Dùng simple clustering: gộp các box gần nhau
        all_boxes = np.array(self.baseline_accumulator)
        used = set()
        
        for i in range(len(all_boxes)):
            if i in used:
                continue
            cx_i, cy_i, w_i, h_i = all_boxes[i]
            cluster = [all_boxes[i]]
            used.add(i)
            
            for j in range(i + 1, len(all_boxes)):
                if j in used:
                    continue
                cx_j, cy_j, w_j, h_j = all_boxes[j]
                size = min(max(w_i, h_i), max(w_j, h_j))
                dist = ((cx_i - cx_j) ** 2 + (cy_i - cy_j) ** 2) ** 0.5
                if dist < self.POSITION_MATCH_RADIUS * size:
                    cluster.append(all_boxes[j])
                    used.add(j)
            
            # Vị trí = trung bình của cluster
            cluster = np.array(cluster)
            mean_pos = tuple(cluster.mean(axis=0))
            self.baseline_positions.append(mean_pos)
        
        self.known_positions = list(self.baseline_positions)
    
    def update(self, frame_idx, boxes_in_roi):
        """
        Cập nhật mỗi frame.
        boxes_in_roi: list of (x1,y1,x2,y2)
        
        Returns: (baseline_count, new_count, ready, display_infos)
          display_infos: list of {"box": (x1,y1,x2,y2), "is_new": bool, "is_baseline": bool}
        """
        self.current_frame = frame_idx
        display_infos = []
        
        # Tính center + size cho mỗi box
        detections = []
        for box in boxes_in_roi:
            x1, y1, x2, y2 = box
            cx = (x1 + x2) / 2
            cy = (y1 + y2) / 2
            w = x2 - x1
            h = y2 - y1
            detections.append((cx, cy, w, h, box))
        
        # ===== GIAI ĐOẠN BASELINE =====
        if not self.baseline_established:
            self.baseline_frame_count += 1
            
            for (cx, cy, w, h, box) in detections:
                self.baseline_accumulator.append((cx, cy, w, h))
                display_infos.append({"box": box, "is_new": False, "is_baseline": True})
            
            if self.baseline_frame_count >= self.BASELINE_FRAMES:
                self._cluster_baseline()
                self.baseline_established = True
            
            return len(set(range(len(self.baseline_positions)))), 0, False, display_infos
        
        # ===== GIAI ĐOẠN ĐẾM =====
        for (cx, cy, w, h, box) in detections:
            if self._is_near_known(cx, cy, w, h):
                # Vị trí đã biết → thùng cũ
                display_infos.append({"box": box, "is_new": False, "is_baseline": True})
            else:
                # Vị trí mới → có thể là thùng mới
                cid = self._is_near_candidate(cx, cy, w, h)
                
                if cid is not None:
                    # Candidate đã tồn tại → tăng count
                    c = self.new_candidates[cid]
                    if frame_idx - c.get("last_seen", 0) <= 3:
                        c["count"] += 1
                    else:
                        c["count"] = 1  # Reset nếu gap quá lớn
                    c["last_seen"] = frame_idx
                    # Cập nhật vị trí (moving average nhẹ)
                    ocx, ocy, ow, oh = c["pos"]
                    c["pos"] = (ocx * 0.7 + cx * 0.3, ocy * 0.7 + cy * 0.3, w, h)
                    c["last_box"] = box
                    
                    if c["count"] >= self.NEW_CONFIRM_FRAMES and not c["confirmed"]:
                        c["confirmed"] = True
                        self.confirmed_new_count += 1
                        # Thêm vào known positions
                        self.known_positions.append(c["pos"])
                    
                    display_infos.append({
                        "box": box,
                        "is_new": c["confirmed"],
                        "is_baseline": False
                    })
                else:
                    # Candidate mới
                    new_id = self.next_candidate_id
                    self.next_candidate_id += 1
                    self.new_candidates[new_id] = {
                        "pos": (cx, cy, w, h),
                        "count": 1,
                        "confirmed": False,
                        "last_seen": frame_idx,
                        "last_box": box
                    }
                    # Chưa confirmed → không hiển thị nổi bật
                    display_infos.append({
                        "box": box,
                        "is_new": False,
                        "is_baseline": False
                    })
        
        return len(self.baseline_positions), self.confirmed_new_count, True, display_infos
    
    def get_baseline_count(self):
        return len(self.baseline_positions)


async def process_video_realtime(video_id: str, video_path: str, roi_points: list, output_path: str, websocket=None):
    """
    Xử lý video với position-based counting:
    - Không phụ thuộc tracking ID
    - Dùng vị trí tâm box để phân biệt thùng cũ/mới
    """
    model = get_model()
    
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        processing_status[video_id] = {"status": "error", "message": "Không thể mở video"}
        return
    
    fps = int(cap.get(cv2.CAP_PROP_FPS))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(output_path, fourcc, fps, (width, height))
    
    roi_polygon = np.array(roi_points, dtype=np.int32)
    
    counter = PositionBasedCounter()
    
    frame_idx = 0
    
    processing_status[video_id] = {
        "status": "processing",
        "progress": 0,
        "total_frames": total_frames,
        "current_count": 0
    }
    
    ws_send_interval = max(1, fps // 10)
    
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        
        frame_idx += 1
        
        # Bước 1: YOLO detect (không dùng track, dùng predict thôi để tránh ID nhảy)
        results = model.predict(frame, conf=0.25, iou=0.3, imgsz=1280, verbose=False)
        
        boxes_in_roi = []
        
        if results and results[0].boxes:
            boxes = results[0].boxes
            xyxys = boxes.xyxy.cpu().numpy()
            confs = boxes.conf.cpu().tolist()
            
            # NMS nghiêm ngặt
            filtered_boxes, filtered_confs = _apply_strict_nms(xyxys, confs, nms_iou=0.15)
            
            for i, box in enumerate(filtered_boxes):
                x1, y1, x2, y2 = box
                cx = (x1 + x2) / 2
                cy = (y1 + y2) / 2
                
                inside = cv2.pointPolygonTest(roi_polygon, (float(cx), float(cy)), False)
                
                if inside >= 0:
                    boxes_in_roi.append(box)
        
        # Bước 2: Position-based counter
        baseline_count, new_count, ready, display_infos = counter.update(frame_idx, boxes_in_roi)
        
        # Bước 3: Vẽ
        for info in display_infos:
            box = info["box"]
            x1, y1, x2, y2 = map(int, box)
            cx = (x1 + x2) // 2
            cy = (y1 + y2) // 2
            
            if info["is_new"]:
                # Thùng MỚI đã xác nhận: viền xanh lá dày
                cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 3)
                cv2.circle(frame, (cx, cy), 6, (0, 0, 255), -1)
                cv2.putText(frame, "MOI", (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
            elif info["is_baseline"]:
                # Thùng cũ (baseline): viền xám mỏng
                cv2.rectangle(frame, (x1, y1), (x2, y2), (180, 180, 180), 1)
        
        # Vẽ ROI
        cv2.polylines(frame, [roi_polygon], isClosed=True, color=(0, 255, 255), thickness=3)
        overlay = frame.copy()
        cv2.fillPoly(overlay, [roi_polygon], (0, 255, 255, 50))
        frame = cv2.addWeighted(overlay, 0.15, frame, 0.85, 0)
        
        # Text
        if not ready:
            cv2.putText(frame, "Dang nhan dien thung ban dau...", (20, 50),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 255), 2)
            bar_w = int((counter.baseline_frame_count / counter.BASELINE_FRAMES) * 300)
            cv2.rectangle(frame, (20, 65), (320, 85), (80, 80, 80), -1)
            cv2.rectangle(frame, (20, 65), (20 + bar_w, 85), (0, 255, 255), -1)
        else:
            cv2.putText(frame, f"Ban dau: {baseline_count}", (20, 50),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.0, (180, 180, 180), 2)
            cv2.putText(frame, f"Them moi: +{new_count}", (20, 100),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 255, 0), 3)
        
        out.write(frame)
        
        # WebSocket
        if websocket and (frame_idx % ws_send_interval == 0):
            try:
                send_frame = frame
                if width > 960:
                    scale = 960 / width
                    send_frame = cv2.resize(frame, (960, int(height * scale)))
                
                _, buffer = cv2.imencode('.jpg', send_frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
                frame_b64 = base64.b64encode(buffer).decode('utf-8')
                
                await websocket.send_text(json.dumps({
                    "type": "frame",
                    "frame": frame_b64,
                    "progress": int((frame_idx / total_frames) * 100),
                    "visible_count": baseline_count,
                    "total_count": new_count,
                    "ready": ready
                }))
            except Exception:
                pass
        
        progress = int((frame_idx / total_frames) * 100)
        processing_status[video_id] = {
            "status": "processing",
            "progress": progress,
            "total_frames": total_frames,
            "current_count": new_count
        }
    
    cap.release()
    out.release()
    
    # H.264
    h264_output = output_path.replace('.mp4', '_h264.mp4')
    try:
        import subprocess
        subprocess.run([
            'ffmpeg', '-y', '-i', output_path,
            '-c:v', 'libx264', '-preset', 'fast',
            '-crf', '23', '-movflags', '+faststart',
            h264_output
        ], capture_output=True, check=True)
        import os
        os.replace(h264_output, output_path)
    except Exception:
        pass
    
    total_count = counter.confirmed_new_count
    
    processing_status[video_id] = {
        "status": "done",
        "progress": 100,
        "total_frames": total_frames,
        "total_count": total_count,
        "baseline_count": counter.get_baseline_count(),
        "output_path": output_path
    }
    
    if websocket:
        try:
            await websocket.send_text(json.dumps({
                "type": "done",
                "total_count": total_count,
                "baseline_count": counter.get_baseline_count(),
                "video_url": f"/results/{video_id}_result.mp4"
            }))
        except Exception:
            pass
    
    return total_count


def extract_first_frame(video_path: str, output_path: str):
    cap = cv2.VideoCapture(video_path)
    ret, frame = cap.read()
    cap.release()
    if ret:
        cv2.imwrite(output_path, frame)
        return True
    return False
