"use client";

import React, { useRef, useState, useEffect, useCallback } from "react";

interface ROIDrawerProps {
  frameUrl: string;
  onROIComplete: (points: number[][]) => void;
}

export default function ROIDrawer({ frameUrl, onROIComplete }: ROIDrawerProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const [points, setPoints] = useState<number[][]>([]);
  const [closed, setClosed] = useState(false);
  const [imageLoaded, setImageLoaded] = useState(false);
  const [imgSize, setImgSize] = useState({ w: 0, h: 0 });
  const [displaySize, setDisplaySize] = useState({ w: 0, h: 0 });
  const imageRef = useRef<HTMLImageElement | null>(null);

  // Load image
  useEffect(() => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => {
      imageRef.current = img;
      setImgSize({ w: img.naturalWidth, h: img.naturalHeight });
      setImageLoaded(true);
    };
    img.src = frameUrl;
  }, [frameUrl]);

  // Resize canvas on load and window resize
  useEffect(() => {
    if (!imageLoaded || !containerRef.current) return;

    const updateSize = () => {
      const container = containerRef.current;
      if (!container) return;
      const maxW = container.clientWidth;
      const scale = Math.min(maxW / imgSize.w, 1);
      setDisplaySize({
        w: Math.round(imgSize.w * scale),
        h: Math.round(imgSize.h * scale),
      });
    };

    updateSize();
    window.addEventListener("resize", updateSize);
    return () => window.removeEventListener("resize", updateSize);
  }, [imageLoaded, imgSize]);

  // Draw canvas
  const draw = useCallback(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    const img = imageRef.current;
    if (!canvas || !ctx || !img || displaySize.w === 0) return;

    canvas.width = displaySize.w;
    canvas.height = displaySize.h;

    ctx.drawImage(img, 0, 0, displaySize.w, displaySize.h);

    if (points.length === 0) return;

    const scaleX = displaySize.w / imgSize.w;
    const scaleY = displaySize.h / imgSize.h;

    // Vẽ vùng ROI bán trong suốt
    if (closed && points.length >= 3) {
      ctx.beginPath();
      ctx.moveTo(points[0][0] * scaleX, points[0][1] * scaleY);
      for (let i = 1; i < points.length; i++) {
        ctx.lineTo(points[i][0] * scaleX, points[i][1] * scaleY);
      }
      ctx.closePath();
      ctx.fillStyle = "rgba(0, 255, 255, 0.15)";
      ctx.fill();
    }

    // Vẽ đường nối
    ctx.beginPath();
    ctx.strokeStyle = "#00e5ff";
    ctx.lineWidth = 2;
    ctx.setLineDash([]);
    ctx.moveTo(points[0][0] * scaleX, points[0][1] * scaleY);
    for (let i = 1; i < points.length; i++) {
      ctx.lineTo(points[i][0] * scaleX, points[i][1] * scaleY);
    }
    if (closed) ctx.closePath();
    ctx.stroke();

    // Vẽ các điểm
    points.forEach((p, i) => {
      ctx.beginPath();
      ctx.arc(p[0] * scaleX, p[1] * scaleY, 6, 0, Math.PI * 2);
      ctx.fillStyle = i === 0 ? "#ff4081" : "#00e5ff";
      ctx.fill();
      ctx.strokeStyle = "#fff";
      ctx.lineWidth = 2;
      ctx.stroke();

      // Hiển thị số thứ tự
      ctx.fillStyle = "#fff";
      ctx.font = "bold 12px sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(`${i + 1}`, p[0] * scaleX, p[1] * scaleY - 12);
    });
  }, [points, closed, displaySize, imgSize]);

  useEffect(() => {
    draw();
  }, [draw]);

  const handleCanvasClick = useCallback(
    (e: React.MouseEvent<HTMLCanvasElement>) => {
      if (closed) return;

      const canvas = canvasRef.current;
      if (!canvas) return;

      const rect = canvas.getBoundingClientRect();
      const clickX = e.clientX - rect.left;
      const clickY = e.clientY - rect.top;

      // Chuyển tọa độ display -> tọa độ gốc image
      const scaleX = imgSize.w / displaySize.w;
      const scaleY = imgSize.h / displaySize.h;
      const origX = Math.round(clickX * scaleX);
      const origY = Math.round(clickY * scaleY);

      setPoints((prev) => [...prev, [origX, origY]]);
    },
    [closed, imgSize, displaySize]
  );

  const handleComplete = useCallback(() => {
    if (points.length < 3) return;
    setClosed(true);
    onROIComplete(points);
  }, [points, onROIComplete]);

  const handleReset = useCallback(() => {
    setPoints([]);
    setClosed(false);
  }, []);

  return (
    <div className="w-full max-w-5xl mx-auto space-y-4">
      <div className="bg-gray-800/50 border border-gray-700 rounded-xl p-4">
        <p className="text-gray-300 text-sm mb-2">
          <span className="text-cyan-400 font-semibold">Hướng dẫn:</span> Click
          lên ảnh để đặt các điểm polygon vùng cần đếm. Cần tối thiểu 3 điểm.
        </p>
        <div className="flex gap-3">
          <button
            onClick={handleComplete}
            disabled={points.length < 3 || closed}
            className={`
              px-6 py-2.5 rounded-xl font-semibold text-sm transition-all duration-200
              ${
                points.length >= 3 && !closed
                  ? "bg-gradient-to-r from-cyan-500 to-blue-600 text-white hover:shadow-lg hover:shadow-cyan-500/25 hover:scale-105"
                  : "bg-gray-700 text-gray-500 cursor-not-allowed"
              }
            `}
          >
            ✓ Hoàn thành vẽ ({points.length} điểm)
          </button>
          <button
            onClick={handleReset}
            className="px-6 py-2.5 rounded-xl font-semibold text-sm bg-gray-700 text-gray-300 hover:bg-gray-600 transition-all duration-200"
          >
            ✕ Xóa vẽ lại
          </button>
        </div>
      </div>

      <div
        ref={containerRef}
        className="relative border border-gray-700 rounded-xl overflow-hidden bg-black"
      >
        {!imageLoaded ? (
          <div className="flex items-center justify-center h-96">
            <div className="w-12 h-12 rounded-full border-4 border-cyan-400 border-t-transparent animate-spin" />
          </div>
        ) : (
          <canvas
            ref={canvasRef}
            onClick={handleCanvasClick}
            className="cursor-crosshair block mx-auto"
            style={{ width: displaySize.w, height: displaySize.h }}
          />
        )}
      </div>
    </div>
  );
}
