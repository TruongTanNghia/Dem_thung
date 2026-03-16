import cv2
import numpy as np
from ultralytics import YOLO
from pathlib import Path
import base64
import json
import asyncio

# Đường dẫn mô hình mặc định
MODEL_PATH = Path(__file__).parent.parent / "segment" / "Train-models" / "box-seg-v2" / "weights" / "best.pt"

# Load model 1 lần duy nhất
_model = None

def get_model():
    global _model
    if _model is None:
        _model = YOLO(str(MODEL_PATH))
    return _model


# Dictionary lưu tiến trình xử lý
processing_status = {}

def _compute_iou(box_a, box_b):
    """Tính IoU giữa 2 box [x1,y1,x2,y2]."""
    x1 = max(box_a[0], box_b[0])
    y1 = max(box_a[1], box_b[1])
    x2 = min(box_a[2], box_b[2])
    y2 = min(box_a[3], box_b[3])
    
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    area_a = (box_a[2] - box_a[0]) * (box_a[3] - box_a[1])
    area_b = (box_b[2] - box_b[0]) * (box_b[3] - box_b[1])
    union = area_a + area_b - inter
    
    return inter / union if union > 0 else 0


def _merge_overlapping_boxes(xyxys, confs, center_dist_ratio=0.6, iou_threshold=0.25):
    """
    Loại bỏ các box bị trùng (cùng 1 thùng mà detect ra 2-3 box).
    
    Gộp nếu MỘT TRONG HAI điều kiện đúng:
    1. Tâm 2 box gần nhau (khoảng cách < center_dist_ratio * kích thước box nhỏ hơn)
    2. IoU giữa 2 box > iou_threshold
    
    Giữ box có confidence cao hơn.
    Returns: set of indices to keep.
    """
    n = len(xyxys)
    if n == 0:
        return set()
    
    suppressed = set()
    
    for i in range(n):
        if i in suppressed:
            continue
        x1_i, y1_i, x2_i, y2_i = xyxys[i]
        cx_i = (x1_i + x2_i) / 2
        cy_i = (y1_i + y2_i) / 2
        size_i = max(x2_i - x1_i, y2_i - y1_i)
        
        for j in range(i + 1, n):
            if j in suppressed:
                continue
            x1_j, y1_j, x2_j, y2_j = xyxys[j]
            cx_j = (x1_j + x2_j) / 2
            cy_j = (y1_j + y2_j) / 2
            size_j = max(x2_j - x1_j, y2_j - y1_j)
            
            # Điều kiện 1: Tâm gần nhau
            dist = ((cx_i - cx_j) ** 2 + (cy_i - cy_j) ** 2) ** 0.5
            threshold = center_dist_ratio * min(size_i, size_j)
            center_close = dist < threshold
            
            # Điều kiện 2: IoU cao (box chồng lấn nhiều)
            iou = _compute_iou(xyxys[i], xyxys[j])
            iou_high = iou > iou_threshold
            
            if center_close or iou_high:
                # Giữ box có confidence cao hơn
                if confs[i] >= confs[j]:
                    suppressed.add(j)
                else:
                    suppressed.add(i)
                    break  # i bị loại, không cần so tiếp
    
    return set(range(n)) - suppressed


async def process_video_realtime(video_id: str, video_path: str, roi_points: list, output_path: str, websocket=None):
    """
    Xử lý video: chạy YOLO tracking, chỉ đếm thùng trong vùng ROI.
    Nếu có websocket, stream từng frame realtime.
    Mỗi thùng chỉ được đếm 1 lần (dùng tracking ID unique).
    """
    model = get_model()
    
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        processing_status[video_id] = {"status": "error", "message": "Không thể mở video"}
        return
    
    # Lấy thông số video
    fps = int(cap.get(cv2.CAP_PROP_FPS))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    
    # Tạo video writer
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(output_path, fourcc, fps, (width, height))
    
    # Chuyển ROI points sang numpy array
    roi_polygon = np.array(roi_points, dtype=np.int32)
    
    # ===== UNIQUE COUNTING =====
    # Set lưu tracking ID đã đếm — mỗi ID chỉ đếm 1 lần
    unique_cartons_in_roi = set()
    
    frame_idx = 0
    
    processing_status[video_id] = {
        "status": "processing",
        "progress": 0,
        "total_frames": total_frames,
        "current_count": 0
    }
    
    # Tính toán frame skip để stream nhanh hơn (gửi ~10 fps qua websocket)
    ws_send_interval = max(1, fps // 10)
    
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        
        frame_idx += 1
        
        # Chạy YOLO tracking — iou=0.3 để loại mạnh box trùng từ gốc
        results = model.track(frame, persist=True, conf=0.25, iou=0.3, imgsz=1280, verbose=False)
        
        current_visible_in_roi = 0  # Số thùng hiện tại đang thấy trong ROI
        
        if results and results[0].boxes:
            boxes = results[0].boxes
            xyxys = boxes.xyxy.cpu().numpy()
            
            # Lấy track IDs nếu có
            track_ids = None
            if boxes.id is not None:
                track_ids = boxes.id.int().cpu().tolist()
            
            # Lấy confidence scores
            confs = boxes.conf.cpu().tolist()
            
            # ===== LỌC BOX BỊ TRÙNG =====
            # Nếu 2 box có tâm quá gần nhau → chỉ giữ box có confidence cao hơn
            keep = _merge_overlapping_boxes(xyxys, confs)
            
            for i, box in enumerate(xyxys):
                if i not in keep:
                    continue  # Box bị loại vì trùng
                
                x1, y1, x2, y2 = map(int, box)
                cx = (x1 + x2) // 2
                cy = (y1 + y2) // 2
                
                # Kiểm tra tâm box có nằm trong ROI polygon không
                inside = cv2.pointPolygonTest(roi_polygon, (float(cx), float(cy)), False)
                
                if inside >= 0:  # Nằm trong ROI
                    current_visible_in_roi += 1
                    
                    # Chỉ đếm mỗi thùng 1 lần — dùng tracking ID
                    if track_ids is not None:
                        unique_cartons_in_roi.add(track_ids[i])
                    
                    # Vẽ bounding box xanh lá cho thùng trong ROI
                    cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
                    cv2.circle(frame, (cx, cy), 5, (0, 0, 255), -1)
                    
                    label = f"#{track_ids[i] if track_ids else i} {confs[i]:.2f}"
                    cv2.putText(frame, label, (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
                else:
                    # Thùng ngoài ROI — vẽ mờ
                    cv2.rectangle(frame, (x1, y1), (x2, y2), (128, 128, 128), 1)
        
        # Vẽ ROI polygon
        cv2.polylines(frame, [roi_polygon], isClosed=True, color=(0, 255, 255), thickness=3)
        
        # Tô vùng ROI bán trong suốt
        overlay = frame.copy()
        cv2.fillPoly(overlay, [roi_polygon], (0, 255, 255, 50))
        frame = cv2.addWeighted(overlay, 0.15, frame, 0.85, 0)
        
        # Hiển thị thông số
        total_unique = len(unique_cartons_in_roi)
        cv2.putText(frame, f"Dang thay: {current_visible_in_roi}", (20, 50),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 255, 0), 3)
        cv2.putText(frame, f"Tong da dem: {total_unique}", (20, 100),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 165, 255), 3)
        
        out.write(frame)
        
        # Gửi frame qua WebSocket (realtime)
        if websocket and (frame_idx % ws_send_interval == 0):
            try:
                # Resize frame nhỏ để gửi nhanh hơn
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
                    "visible_count": current_visible_in_roi,
                    "total_count": total_unique
                }))
            except Exception:
                pass  # Client disconnected
        
        # Cập nhật tiến trình
        progress = int((frame_idx / total_frames) * 100)
        processing_status[video_id] = {
            "status": "processing",
            "progress": progress,
            "total_frames": total_frames,
            "current_count": total_unique
        }
    
    cap.release()
    out.release()
    
    # Chuyển đổi output video sang H.264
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
    
    total_count = len(unique_cartons_in_roi)
    
    # Hoàn thành
    processing_status[video_id] = {
        "status": "done",
        "progress": 100,
        "total_frames": total_frames,
        "total_count": total_count,
        "output_path": output_path
    }
    
    # Gửi thông báo hoàn thành qua WebSocket
    if websocket:
        try:
            await websocket.send_text(json.dumps({
                "type": "done",
                "total_count": total_count,
                "video_url": f"/results/{video_id}_result.mp4"
            }))
        except Exception:
            pass
    
    return total_count


def extract_first_frame(video_path: str, output_path: str):
    """Trích xuất frame đầu tiên của video."""
    cap = cv2.VideoCapture(video_path)
    ret, frame = cap.read()
    cap.release()
    if ret:
        cv2.imwrite(output_path, frame)
        return True
    return False
