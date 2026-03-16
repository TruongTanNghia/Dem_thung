"use client";

import React, { useCallback, useState } from "react";

interface VideoUploaderProps {
  onUploaded: (videoId: string, frameUrl: string) => void;
}

export default function VideoUploader({ onUploaded }: VideoUploaderProps) {
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [dragOver, setDragOver] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleUpload = useCallback(
    async (file: File) => {
      setUploading(true);
      setProgress(0);
      setError(null);

      const formData = new FormData();
      formData.append("file", file);

      try {
        const xhr = new XMLHttpRequest();
        xhr.open("POST", "http://localhost:8000/api/upload");

        xhr.upload.onprogress = (e) => {
          if (e.lengthComputable) {
            setProgress(Math.round((e.loaded / e.total) * 100));
          }
        };

        xhr.onload = () => {
          if (xhr.status === 200) {
            const data = JSON.parse(xhr.responseText);
            onUploaded(data.video_id, `http://localhost:8000${data.frame_url}`);
          } else {
            setError("Upload thất bại. Vui lòng thử lại.");
          }
          setUploading(false);
        };

        xhr.onerror = () => {
          setError("Lỗi kết nối server. Đảm bảo backend đang chạy.");
          setUploading(false);
        };

        xhr.send(formData);
      } catch {
        setError("Có lỗi xảy ra khi upload.");
        setUploading(false);
      }
    },
    [onUploaded]
  );

  const handleDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      setDragOver(false);
      const file = e.dataTransfer.files[0];
      if (file && file.type.startsWith("video/")) {
        handleUpload(file);
      } else {
        setError("Vui lòng chọn file video.");
      }
    },
    [handleUpload]
  );

  const handleFileSelect = useCallback(
    (e: React.ChangeEvent<HTMLInputElement>) => {
      const file = e.target.files?.[0];
      if (file) handleUpload(file);
    },
    [handleUpload]
  );

  return (
    <div className="w-full max-w-2xl mx-auto">
      <div
        onDrop={handleDrop}
        onDragOver={(e) => {
          e.preventDefault();
          setDragOver(true);
        }}
        onDragLeave={() => setDragOver(false)}
        className={`
          relative border-2 border-dashed rounded-2xl p-12 text-center cursor-pointer
          transition-all duration-300 ease-out
          ${
            dragOver
              ? "border-cyan-400 bg-cyan-400/10 scale-[1.02]"
              : "border-gray-600 bg-gray-800/50 hover:border-cyan-500/50 hover:bg-gray-800/80"
          }
        `}
      >
        {uploading ? (
          <div className="space-y-4">
            <div className="w-16 h-16 mx-auto rounded-full border-4 border-cyan-400 border-t-transparent animate-spin" />
            <p className="text-gray-300 text-lg">Đang upload... {progress}%</p>
            <div className="w-full bg-gray-700 rounded-full h-3 overflow-hidden">
              <div
                className="h-full rounded-full bg-gradient-to-r from-cyan-500 to-purple-500 transition-all duration-300"
                style={{ width: `${progress}%` }}
              />
            </div>
          </div>
        ) : (
          <label className="cursor-pointer block">
            <input
              type="file"
              accept="video/*"
              onChange={handleFileSelect}
              className="hidden"
            />
            <div className="space-y-4">
              <div className="w-20 h-20 mx-auto rounded-2xl bg-gradient-to-br from-cyan-500/20 to-purple-500/20 flex items-center justify-center">
                <svg
                  className="w-10 h-10 text-cyan-400"
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                  strokeWidth={1.5}
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M3 16.5v2.25A2.25 2.25 0 005.25 21h13.5A2.25 2.25 0 0021 18.75V16.5m-13.5-9L12 3m0 0l4.5 4.5M12 3v13.5"
                  />
                </svg>
              </div>
              <div>
                <p className="text-xl font-semibold text-gray-200">
                  Kéo thả video vào đây
                </p>
                <p className="text-gray-400 mt-1">
                  hoặc{" "}
                  <span className="text-cyan-400 underline underline-offset-2">
                    nhấn để chọn file
                  </span>
                </p>
              </div>
              <p className="text-sm text-gray-500">
                Hỗ trợ: MP4, AVI, MOV, MKV
              </p>
            </div>
          </label>
        )}
      </div>

      {error && (
        <div className="mt-4 p-4 bg-red-500/10 border border-red-500/30 rounded-xl text-red-400 text-center">
          {error}
        </div>
      )}
    </div>
  );
}
