"use client";

import React, { useEffect, useState, useRef, useCallback } from "react";

interface ResultViewerProps {
  videoId: string;
  roiPoints: number[][];
}

export default function ResultViewer({ videoId, roiPoints }: ResultViewerProps) {
  const [status, setStatus] = useState<string>("connecting");
  const [progress, setProgress] = useState(0);
  const [newCount, setNewCount] = useState(0);
  const [baselineCount, setBaselineCount] = useState(0);
  const [ready, setReady] = useState(false);
  const [videoUrl, setVideoUrl] = useState<string | null>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const wsRef = useRef<WebSocket | null>(null);

  const connectWebSocket = useCallback(() => {
    const ws = new WebSocket(`ws://localhost:8000/ws/process/${videoId}`);
    wsRef.current = ws;

    ws.onopen = () => {
      setStatus("processing");
      ws.send(JSON.stringify({ roi_points: roiPoints }));
    };

    ws.onmessage = (event) => {
      const data = JSON.parse(event.data);

      if (data.type === "frame") {
        const img = new Image();
        img.onload = () => {
          const canvas = canvasRef.current;
          if (!canvas) return;
          canvas.width = img.width;
          canvas.height = img.height;
          const ctx = canvas.getContext("2d");
          if (ctx) {
            ctx.drawImage(img, 0, 0);
          }
        };
        img.src = `data:image/jpeg;base64,${data.frame}`;

        setProgress(data.progress || 0);
        setBaselineCount(data.visible_count || 0);
        setNewCount(data.total_count || 0);
        setReady(data.ready !== false);
      } else if (data.type === "done") {
        setStatus("done");
        setProgress(100);
        setNewCount(data.total_count || 0);
        setBaselineCount(data.baseline_count || 0);
        setVideoUrl(`http://localhost:8000${data.video_url}`);
      } else if (data.type === "error") {
        setStatus("error");
      }
    };

    ws.onerror = () => {
      setStatus("error");
    };

    ws.onclose = () => {};
  }, [videoId, roiPoints]);

  useEffect(() => {
    connectWebSocket();
    return () => {
      if (wsRef.current) {
        wsRef.current.close();
      }
    };
  }, [connectWebSocket]);

  return (
    <div className="w-full max-w-5xl mx-auto space-y-6">
      {/* Stats bar */}
      <div className="grid grid-cols-3 gap-4">
        <div className="bg-gray-800/60 border border-gray-700 rounded-xl p-4 text-center">
          <p className="text-3xl font-bold text-gray-400">{baselineCount}</p>
          <p className="text-gray-500 text-sm mt-1">Thùng ban đầu</p>
        </div>
        <div className="bg-gray-800/60 border border-green-600/30 rounded-xl p-4 text-center">
          <p className="text-4xl font-extrabold text-green-400">{newCount}</p>
          <p className="text-gray-500 text-sm mt-1">🆕 Thùng thêm mới</p>
        </div>
        <div className="bg-gray-800/60 border border-gray-700 rounded-xl p-4 text-center">
          <p className="text-3xl font-bold text-purple-400">{progress}%</p>
          <p className="text-gray-500 text-sm mt-1">Tiến trình</p>
        </div>
      </div>

      {/* Calibration notice */}
      {status === "processing" && !ready && (
        <div className="bg-yellow-500/10 border border-yellow-500/30 rounded-xl p-4 text-center">
          <p className="text-yellow-400 font-semibold">⏳ Đang nhận diện thùng ban đầu trên xe...</p>
          <p className="text-gray-500 text-sm mt-1">Vui lòng chờ, hệ thống đang ghi nhận baseline</p>
        </div>
      )}

      {/* Progress bar */}
      {status === "processing" && (
        <div className="w-full h-3 bg-gray-700 rounded-full overflow-hidden">
          <div
            className="h-full rounded-full bg-gradient-to-r from-cyan-500 via-blue-500 to-purple-500 transition-all duration-300 relative"
            style={{ width: `${progress}%` }}
          >
            <div className="absolute inset-0 bg-white/20 animate-pulse" />
          </div>
        </div>
      )}

      {/* Real-time video canvas */}
      {(status === "connecting" || status === "processing") && (
        <div className="border border-gray-700 rounded-2xl overflow-hidden bg-black relative">
          {status === "connecting" && (
            <div className="absolute inset-0 flex items-center justify-center bg-gray-900/80 z-10">
              <div className="text-center space-y-3">
                <div className="w-12 h-12 mx-auto rounded-full border-4 border-cyan-400 border-t-transparent animate-spin" />
                <p className="text-gray-300">Đang kết nối...</p>
              </div>
            </div>
          )}
          <canvas ref={canvasRef} className="w-full block" />
          {status === "processing" && (
            <div className="absolute top-4 right-4 bg-red-600 text-white text-xs font-bold px-3 py-1.5 rounded-full animate-pulse flex items-center gap-1.5">
              <span className="w-2 h-2 bg-white rounded-full" />
              LIVE
            </div>
          )}
        </div>
      )}

      {/* Done state */}
      {status === "done" && (
        <div className="space-y-6">
          <div className="bg-gradient-to-br from-green-500/10 to-cyan-500/10 border border-green-500/30 rounded-2xl p-8">
            <div className="text-center space-y-4">
              <div className="w-16 h-16 mx-auto rounded-full bg-gradient-to-br from-green-400 to-cyan-500 flex items-center justify-center">
                <svg className="w-8 h-8 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={3}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                </svg>
              </div>
              <h3 className="text-2xl font-bold text-gray-100">Xử lý hoàn tất!</h3>

              <div className="flex items-center justify-center gap-6">
                <div className="bg-gray-900/60 rounded-2xl px-6 py-4">
                  <p className="text-2xl font-bold text-gray-400">{baselineCount}</p>
                  <p className="text-gray-500 text-xs mt-1">Ban đầu</p>
                </div>
                <div className="text-3xl text-gray-600">+</div>
                <div className="bg-gray-900/60 rounded-2xl px-8 py-4 border border-green-500/30">
                  <p className="text-5xl font-extrabold text-green-400">{newCount}</p>
                  <p className="text-gray-500 text-xs mt-1">Thêm mới</p>
                </div>
                <div className="text-3xl text-gray-600">=</div>
                <div className="bg-gray-900/60 rounded-2xl px-6 py-4">
                  <p className="text-2xl font-bold text-cyan-400">{baselineCount + newCount}</p>
                  <p className="text-gray-500 text-xs mt-1">Tổng cộng</p>
                </div>
              </div>
            </div>
          </div>

          {videoUrl && (
            <div className="border border-gray-700 rounded-2xl overflow-hidden bg-black">
              <video src={videoUrl} controls className="w-full" autoPlay muted />
            </div>
          )}

          {videoUrl && (
            <div className="text-center">
              <a
                href={videoUrl}
                download={`result_${videoId}.mp4`}
                className="inline-flex items-center gap-2 px-8 py-3 rounded-xl bg-gradient-to-r from-cyan-500 to-purple-600 text-white font-semibold hover:shadow-lg hover:shadow-cyan-500/25 transition-all duration-200 hover:scale-105"
              >
                <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
                </svg>
                Tải video kết quả
              </a>
            </div>
          )}
        </div>
      )}

      {status === "error" && (
        <div className="bg-red-500/10 border border-red-500/30 rounded-2xl p-8 text-center">
          <p className="text-red-400 text-xl font-semibold">Có lỗi xảy ra</p>
          <p className="text-gray-500 mt-2">Vui lòng thử lại</p>
        </div>
      )}
    </div>
  );
}
