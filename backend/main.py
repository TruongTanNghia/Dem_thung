import uuid
import asyncio
from pathlib import Path

from fastapi import FastAPI, UploadFile, File, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from processor import process_video_realtime, extract_first_frame, processing_status

app = FastAPI(title="Carton Counter API")

# CORS cho frontend Next.js
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Thư mục lưu trữ
BASE_DIR = Path(__file__).parent.parent
UPLOADS_DIR = BASE_DIR / "uploads"
RESULTS_DIR = BASE_DIR / "results"
UPLOADS_DIR.mkdir(exist_ok=True)
RESULTS_DIR.mkdir(exist_ok=True)

# Serve static files
app.mount("/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")
app.mount("/results", StaticFiles(directory=str(RESULTS_DIR)), name="results")


class ProcessRequest(BaseModel):
    video_id: str
    roi_points: list  # [[x1,y1], [x2,y2], ...]


@app.post("/api/upload")
async def upload_video(file: UploadFile = File(...)):
    """Upload video và trả về video_id + URL frame đầu tiên."""
    video_id = str(uuid.uuid4())[:8]
    
    # Lưu video
    video_ext = Path(file.filename).suffix or ".mp4"
    video_filename = f"{video_id}{video_ext}"
    video_path = UPLOADS_DIR / video_filename
    
    with open(video_path, "wb") as f:
        content = await file.read()
        f.write(content)
    
    # Trích xuất frame đầu tiên
    frame_filename = f"{video_id}_frame.jpg"
    frame_path = UPLOADS_DIR / frame_filename
    success = extract_first_frame(str(video_path), str(frame_path))
    
    if not success:
        return JSONResponse(status_code=400, content={"error": "Không thể đọc video"})
    
    return {
        "video_id": video_id,
        "video_filename": video_filename,
        "frame_url": f"/uploads/{frame_filename}",
    }


@app.websocket("/ws/process/{video_id}")
async def websocket_process(websocket: WebSocket, video_id: str):
    """WebSocket endpoint: nhận ROI points, stream frames realtime."""
    await websocket.accept()
    
    try:
        # Nhận ROI data từ client
        data = await websocket.receive_json()
        roi_points = data.get("roi_points", [])
        
        # Tìm video file
        video_files = list(UPLOADS_DIR.glob(f"{video_id}.*"))
        video_files = [f for f in video_files if not f.name.endswith("_frame.jpg")]
        
        if not video_files:
            await websocket.send_json({"type": "error", "message": "Không tìm thấy video"})
            await websocket.close()
            return
        
        video_path = str(video_files[0])
        output_path = str(RESULTS_DIR / f"{video_id}_result.mp4")
        
        # Xử lý video realtime với WebSocket
        await process_video_realtime(video_id, video_path, roi_points, output_path, websocket)
        
    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await websocket.send_json({"type": "error", "message": str(e)})
        except:
            pass


@app.get("/api/status/{video_id}")
async def get_status(video_id: str):
    """Kiểm tra tiến trình xử lý (fallback nếu không dùng WebSocket)."""
    if video_id not in processing_status:
        return {"status": "not_found"}
    return processing_status[video_id]


@app.get("/api/result/{video_id}")
async def get_result(video_id: str):
    """Trả về kết quả xử lý."""
    if video_id not in processing_status:
        return JSONResponse(status_code=404, content={"error": "Không tìm thấy"})
    
    status = processing_status[video_id]
    if status["status"] != "done":
        return JSONResponse(status_code=202, content={"message": "Đang xử lý", **status})
    
    return {
        "status": "done",
        "total_count": status["total_count"],
        "video_url": f"/results/{video_id}_result.mp4"
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
