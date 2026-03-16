"use client";

import { useState, useCallback } from "react";
import VideoUploader from "@/components/VideoUploader";
import ROIDrawer from "@/components/ROIDrawer";
import ResultViewer from "@/components/ResultViewer";

const steps = [
  { num: 1, label: "Upload Video", icon: "📤" },
  { num: 2, label: "Vẽ Vùng Đếm", icon: "✏️" },
  { num: 3, label: "Kết Quả", icon: "📊" },
];

export default function Home() {
  const [currentStep, setCurrentStep] = useState(1);
  const [videoId, setVideoId] = useState<string | null>(null);
  const [frameUrl, setFrameUrl] = useState<string | null>(null);
  const [roiPoints, setRoiPoints] = useState<number[][] | null>(null);

  const handleUploaded = useCallback((id: string, url: string) => {
    setVideoId(id);
    setFrameUrl(url);
    setCurrentStep(2);
  }, []);

  const handleROIComplete = useCallback((points: number[][]) => {
    setRoiPoints(points);
  }, []);

  const handleStartProcessing = useCallback(() => {
    if (!videoId || !roiPoints) return;
    // Chuyển sang step 3, WebSocket sẽ tự kết nối và xử lý
    setCurrentStep(3);
  }, [videoId, roiPoints]);

  const handleReset = useCallback(() => {
    setCurrentStep(1);
    setVideoId(null);
    setFrameUrl(null);
    setRoiPoints(null);
  }, []);

  return (
    <div className="min-h-screen bg-gradient-to-br from-gray-950 via-gray-900 to-gray-950 text-white">
      {/* Header */}
      <header className="border-b border-gray-800/50 backdrop-blur-sm bg-gray-950/50 sticky top-0 z-50">
        <div className="max-w-7xl mx-auto px-6 py-4 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-cyan-500 to-purple-600 flex items-center justify-center text-lg font-bold">
              📦
            </div>
            <div>
              <h1 className="text-xl font-bold bg-gradient-to-r from-cyan-400 to-purple-400 bg-clip-text text-transparent">
                Carton Counter AI
              </h1>
              <p className="text-xs text-gray-500">
                Hệ thống đếm thùng carton thông minh
              </p>
            </div>
          </div>
          {currentStep > 1 && (
            <button
              onClick={handleReset}
              className="px-4 py-2 text-sm rounded-lg bg-gray-800 text-gray-300 hover:bg-gray-700 transition-colors"
            >
              ↻ Bắt đầu lại
            </button>
          )}
        </div>
      </header>

      {/* Stepper */}
      <div className="max-w-3xl mx-auto px-6 py-8">
        <div className="flex items-center justify-between relative">
          {/* Background line */}
          <div className="absolute top-6 left-12 right-12 h-0.5 bg-gray-800" />
          <div
            className="absolute top-6 left-12 h-0.5 bg-gradient-to-r from-cyan-500 to-purple-500 transition-all duration-500"
            style={{ width: `${((currentStep - 1) / 2) * (100 - 16)}%` }}
          />

          {steps.map((step) => (
            <div key={step.num} className="relative z-10 flex flex-col items-center">
              <div
                className={`
                  w-12 h-12 rounded-full flex items-center justify-center text-lg font-bold
                  transition-all duration-300
                  ${
                    currentStep >= step.num
                      ? "bg-gradient-to-br from-cyan-500 to-purple-600 shadow-lg shadow-cyan-500/25"
                      : "bg-gray-800 text-gray-500 border border-gray-700"
                  }
                `}
              >
                {currentStep > step.num ? "✓" : step.icon}
              </div>
              <p
                className={`mt-2 text-sm font-medium transition-colors ${
                  currentStep >= step.num ? "text-gray-200" : "text-gray-600"
                }`}
              >
                {step.label}
              </p>
            </div>
          ))}
        </div>
      </div>

      {/* Content */}
      <main className="max-w-7xl mx-auto px-6 pb-16">
        {/* Step 1: Upload */}
        {currentStep === 1 && <VideoUploader onUploaded={handleUploaded} />}

        {/* Step 2: Draw ROI */}
        {currentStep === 2 && frameUrl && (
          <div className="space-y-6">
            <ROIDrawer frameUrl={frameUrl} onROIComplete={handleROIComplete} />

            {roiPoints && roiPoints.length >= 3 && (
              <div className="text-center">
                <button
                  onClick={handleStartProcessing}
                  className="inline-flex items-center gap-3 px-10 py-4 rounded-2xl text-lg font-bold transition-all duration-300 bg-gradient-to-r from-cyan-500 to-purple-600 text-white hover:shadow-2xl hover:shadow-cyan-500/30 hover:scale-105"
                >
                  🚀 Bắt đầu đếm thùng
                </button>
              </div>
            )}
          </div>
        )}

        {/* Step 3: Results */}
        {currentStep === 3 && videoId && roiPoints && <ResultViewer videoId={videoId} roiPoints={roiPoints} />}
      </main>
    </div>
  );
}
