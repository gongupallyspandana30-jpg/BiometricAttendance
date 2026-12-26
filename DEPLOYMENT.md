# FACE MATRIX — Deployment Guide

This guide covers deploying **FACE MATRIX** (FastAPI + vanilla ES-module SPA + SQLite + OpenCV YuNet/SFace + GPS Geofencing) to production.

## Important Prerequisites

1. **HTTPS is mandatory in production:** Browsers block both the **Webcam API** (`getUserMedia`) and **GPS Geolocation API** (`navigator.geolocation`) on non-HTTPS origins (except `localhost` / `127.0.0.1`). Render, Railway, Fly.io, and reverse proxies like Caddy/Nginx provide HTTPS automatically.
2. **Persistent storage for SQLite:** Mount a persistent volume at `/data` and set `FACE_MATRIX_DATA_DIR=/data` so student accounts, biometric templates, campus coordinates, and attendance records survive container restarts and redeploys.
3. **Pretrained ONNX models:** `models/face_detection_yunet_2023mar.onnx` (~232 KB) and `models/face_recognition_sface_2021dec.onnx` (~39 MB) must be present in the deployed image/repo.
4. **Never commit local data or secrets:** `.gitignore` and `.dockerignore` exclude `data/*.db*` and `.env` so local biometric records are never leaked into Git or Docker images.
5. **Single-worker process:** SQLite + in-memory rate limits are designed for a single Uvicorn worker (`--workers 1`, default).

---

## Option 1 — Render (Recommended Blueprint)

1. Push the contents of this `LinearAlgebra_Project/` folder to a private GitHub repository (including `models/`).
2. In Render, click **New → Blueprint** and select your repository (Render auto-detects `render.yaml`).
3. Set the prompted environment variables:
   - `FACE_MATRIX_ADMIN_PASSWORD` — strong initial password for `admin`
   - `FACE_MATRIX_STAFF_PASSWORD` — strong initial password for `staff`
   - `ALLOWED_ORIGINS` — e.g. `https://your-service.onrender.com`
4. Deploy. Render attaches a 1 GB persistent disk at `/data`, enables HTTPS, and monitors `/api/health`.

---

## Option 2 — Docker (Any VPS / Railway / Fly.io)

```bash
docker build -t face-matrix:latest .
docker run -d --name face-matrix \
  -p 8000:8000 \
  -v face_matrix_data:/data \
  -e FACE_MATRIX_ENV=production \
  -e FACE_MATRIX_DATA_DIR=/data \
  -e FACE_MATRIX_ADMIN_PASSWORD="StrongAdminPassword!" \
  -e FACE_MATRIX_STAFF_PASSWORD="StrongStaffPassword!" \
  -e ALLOWED_ORIGINS="https://attendance.yourcollege.edu" \
  face-matrix:latest
```

Place Nginx, Caddy, or a cloud load balancer in front to terminate **HTTPS**.

---

## Option 3 — Direct Python Server (Single Host)

```bash
pip install -r requirements.txt
export FACE_MATRIX_ENV=production
export FACE_MATRIX_DATA_DIR=/var/lib/face-matrix
export FACE_MATRIX_ADMIN_PASSWORD="StrongAdminPassword!"
export FACE_MATRIX_STAFF_PASSWORD="StrongStaffPassword!"
export ALLOWED_ORIGINS="https://attendance.yourcollege.edu"
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'
```

---

## Post-Deployment Verification Checklist

1. Open `https://<your-domain>/api/health` and confirm:
   - `"status": "online"`
   - `"database_connected": true`
   - `"recognition_model.ready": true`
2. Log in as **Administrator** using `admin` and your `FACE_MATRIX_ADMIN_PASSWORD`.
3. Open **Settings → Campus Location** and verify your fixed college coordinates (`17.53974595771374`, `78.91668390161175`), radius (`100 m`), and max GPS accuracy (`50 m`) at the actual campus entrance.
4. Confirm students can log in, grant camera & location permissions over HTTPS, enroll their face, and mark attendance inside the campus geofence while being rejected outside it.
5. Schedule regular database backups via **Settings → Privacy & Data → Database Backup** (or back up `/data/face_matrix.db`).
