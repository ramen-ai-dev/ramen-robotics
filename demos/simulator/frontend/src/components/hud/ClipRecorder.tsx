import { useRef, useState } from "react";

interface ClipRecorderProps {
  scenarioId: string;
}

export function ClipRecorder({ scenarioId }: ClipRecorderProps) {
  const [recording, setRecording] = useState(false);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);

  const toggleRecording = () => {
    if (recording && recorderRef.current) {
      recorderRef.current.stop();
      setRecording(false);
      return;
    }

    const canvas = document.querySelector<HTMLCanvasElement>(".canvas-layer canvas");
    if (!canvas || typeof canvas.captureStream !== "function" || typeof MediaRecorder === "undefined") {
      return;
    }

    const stream = canvas.captureStream(30);
    const mimeType = MediaRecorder.isTypeSupported("video/webm;codecs=vp9")
      ? "video/webm;codecs=vp9"
      : "video/webm";
    const recorder = new MediaRecorder(stream, { mimeType });
    chunksRef.current = [];
    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) {
        chunksRef.current.push(event.data);
      }
    };
    recorder.onstop = () => {
      const blob = new Blob(chunksRef.current, { type: "video/webm" });
      const url = URL.createObjectURL(blob);
      const stamp = new Date().toISOString().replace(/[:.]/g, "-");
      const link = document.createElement("a");
      link.href = url;
      link.download = `ramen-robotics-${scenarioId}-${stamp}.webm`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      stream.getTracks().forEach((track) => track.stop());
    };

    recorderRef.current = recorder;
    recorder.start();
    setRecording(true);
  };

  return (
    <button
      type="button"
      className={`icon-btn ${recording ? "recording" : ""}`}
      onClick={toggleRecording}
      title="Record WebM clip of the 3D viewport directly to your local Downloads folder"
    >
      {recording ? "Stop Clip" : "Record Clip"}
    </button>
  );
}
