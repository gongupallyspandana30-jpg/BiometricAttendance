// Real browser MediaDevices webcam controller — NO simulated or fake feeds.
export class BiometricCamera {
  constructor(videoEl, overlayCanvasEl = null) {
    this.video = videoEl;
    this.overlay = overlayCanvasEl;
    this.stream = null;
    this.mode = "stopped"; // stopped | webcam
    this.detectTimer = null;
    this.detectInFlight = false;
    this.disposed = false;
  }

  async startWebcam(deviceId = "") {
    this.stop();
    this.disposed = false;
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      throw new Error("Webcam API (MediaDevices) is not available in this browser or requires localhost/HTTPS.");
    }
    const videoConstraints = {
      width: { ideal: 640 },
      height: { ideal: 480 },
      ...(deviceId ? { deviceId: { exact: deviceId } } : { facingMode: "user" }),
    };
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        video: videoConstraints,
        audio: false,
      });
    } catch (err) {
      // Retry without exact deviceId if a previously saved camera was unplugged
      if (deviceId && (err.name === "OverconstrainedError" || err.name === "NotFoundError")) {
        this.stream = await navigator.mediaDevices.getUserMedia({
          video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: "user" },
          audio: false,
        });
      } else if (err.name === "NotAllowedError" || err.name === "PermissionDeniedError") {
        throw new Error("Camera permission was denied. Allow webcam access in your browser settings and try again.");
      }
      if (err.name === "NotFoundError" || err.name === "DevicesNotFoundError") {
        throw new Error("No webcam device detected on this computer.");
      }
      if (err.name === "NotReadableError" || err.name === "TrackStartError") {
        throw new Error("Webcam is currently in use by another application.");
      }
      throw new Error(err.message || "Unable to access webcam.");
    }

    if (this.disposed) {
      if (this.stream) {
        this.stream.getTracks().forEach((t) => t.stop());
        this.stream = null;
      }
      return "stopped";
    }
    this.video.srcObject = this.stream;
    this.video.style.display = "block";
    if (this.overlay) this.overlay.style.display = "block";
    await this.video.play();
    this.mode = "webcam";
    this.syncOverlaySize();
    return "webcam";
  }

  syncOverlaySize() {
    if (!this.overlay || !this.video) return;
    const rect = this.video.getBoundingClientRect();
    if (rect.width > 0 && rect.height > 0) {
      this.overlay.width = Math.round(rect.width);
      this.overlay.height = Math.round(rect.height);
    }
  }

  clearOverlay() {
    if (!this.overlay) return;
    const ctx = this.overlay.getContext("2d");
    ctx.clearRect(0, 0, this.overlay.width, this.overlay.height);
  }

  drawFaceBoxes(detection) {
    if (!this.overlay || !this.video || this.mode !== "webcam") return;
    this.syncOverlaySize();
    const ctx = this.overlay.getContext("2d");
    const cw = this.overlay.width;
    const ch = this.overlay.height;
    ctx.clearRect(0, 0, cw, ch);

    if (!detection || !detection.faces || !detection.faces.length) return;
    const iw = detection.image_width || this.video.videoWidth || cw;
    const ih = detection.image_height || this.video.videoHeight || ch;
    const sx = cw / iw;
    const sy = ch / ih;
    const multiple = detection.faces.length > 1;

    detection.faces.forEach((f, idx) => {
      const [x, y, w, h] = f.bbox;
      const bx = x * sx;
      const by = y * sy;
      const bw = w * sx;
      const bh = h * sy;
      const color = multiple ? "#FFB547" : "#16BD85";

      ctx.strokeStyle = color;
      ctx.lineWidth = 2.5;
      ctx.strokeRect(bx, by, bw, bh);

      // Corner accents
      const cLen = Math.min(18, bw * 0.2, bh * 0.2);
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.moveTo(bx, by + cLen); ctx.lineTo(bx, by); ctx.lineTo(bx + cLen, by);
      ctx.moveTo(bx + bw - cLen, by); ctx.lineTo(bx + bw, by); ctx.lineTo(bx + bw, by + cLen);
      ctx.moveTo(bx, by + bh - cLen); ctx.lineTo(bx, by + bh); ctx.lineTo(bx + cLen, by + bh);
      ctx.moveTo(bx + bw - cLen, by + bh); ctx.lineTo(bx + bw, by + bh); ctx.lineTo(bx + bw, by + bh - cLen);
      ctx.stroke();

      // Label tag
      const label = multiple
        ? `FACE #${idx + 1} (${Math.round(f.score * 100)}%)`
        : `FACE DETECTED · ${Math.round(f.score * 100)}%`;
      ctx.font = "bold 11px Consolas, monospace";
      const tw = ctx.measureText(label).width + 12;
      ctx.fillStyle = color;
      ctx.fillRect(bx, Math.max(0, by - 20), tw, 18);
      ctx.fillStyle = "#FFFFFF";
      ctx.fillText(label, bx + 6, Math.max(13, by - 7));

      // Draw actual YuNet 5 landmarks
      if (Array.isArray(f.landmarks)) {
        ctx.fillStyle = "#12CBEA";
        f.landmarks.forEach(([lx, ly]) => {
          ctx.beginPath();
          ctx.arc(lx * sx, ly * sy, 2.8, 0, Math.PI * 2);
          ctx.fill();
        });
      }
    });
  }

  captureFrameDataURL(maxWidth = 640) {
    if (this.mode !== "webcam" || !this.video || this.video.videoWidth === 0) {
      return null;
    }
    const vw = this.video.videoWidth;
    const vh = this.video.videoHeight;
    const scale = vw > maxWidth ? maxWidth / vw : 1;
    const tw = Math.round(vw * scale);
    const th = Math.round(vh * scale);
    const tmp = document.createElement("canvas");
    tmp.width = tw;
    tmp.height = th;
    tmp.getContext("2d").drawImage(this.video, 0, 0, tw, th);
    return tmp.toDataURL("image/jpeg", 0.92);
  }

  async captureBurst(count = 3, intervalMs = 260) {
    const frames = [];
    for (let i = 0; i < count; i++) {
      const f = this.captureFrameDataURL(640);
      if (f) frames.push(f);
      if (i < count - 1) {
        await new Promise((res) => setTimeout(res, intervalMs));
      }
    }
    return frames;
  }

  startDetectionLoop(detectFn, onResult, intervalMs = 750) {
    this.stopDetectionLoop();
    const tick = async () => {
      if (this.disposed || this.mode !== "webcam" || this.detectInFlight) return;
      const frame = this.captureFrameDataURL(480);
      if (!frame) return;
      this.detectInFlight = true;
      try {
        const res = await detectFn(frame);
        if (!this.disposed && this.mode === "webcam") {
          this.drawFaceBoxes(res);
          if (onResult) onResult(res);
        }
      } catch (err) {
        if (!this.disposed && this.mode === "webcam" && onResult) onResult(null, err);
      } finally {
        this.detectInFlight = false;
      }
    };
    this.detectTimer = setInterval(tick, intervalMs);
    tick();
  }

  stopDetectionLoop() {
    if (this.detectTimer) {
      clearInterval(this.detectTimer);
      this.detectTimer = null;
    }
    this.detectInFlight = false;
    this.clearOverlay();
  }

  stop() {
    this.disposed = true;
    this.stopDetectionLoop();
    if (this.stream) {
      this.stream.getTracks().forEach((t) => t.stop());
      this.stream = null;
    }
    if (this.video) {
      this.video.srcObject = null;
      this.video.style.display = "none";
    }
    if (this.overlay) {
      this.overlay.style.display = "none";
    }
    this.mode = "stopped";
  }
}
