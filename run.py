"""One-command launcher for FACE MATRIX (local & cloud deployment)."""
import os
import uvicorn


if __name__ == "__main__":
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    is_prod = os.getenv("FACE_MATRIX_ENV", "development").strip().lower() == "production"
    print("=" * 64)
    print("  FACE MATRIX — AI Biometric Attendance System")
    print("  INTELLIGENCE BEHIND EVERY IDENTITY.")
    print(f"  Listening: http://{host}:{port}  (env={'production' if is_prod else 'development'})")
    if not is_prod:
        print("  Dev Admin Login: admin / (see seed_data.py or FACE_MATRIX_ADMIN_PASSWORD)")
    print("=" * 64)
    uvicorn.run("backend.main:app", host=host, port=port, reload=False, proxy_headers=True, forwarded_allow_ips="*")
