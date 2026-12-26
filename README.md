# FACE MATRIX
**INTELLIGENCE BEHIND EVERY IDENTITY.**

An AI-powered student biometric attendance and **Module 3 (Matrices, Determinants & Inverses)** intelligence system built with FastAPI, SQLite, NumPy/SciPy, Pillow, WebRTC, and a futuristic zero-dependency dark glassmorphism SPA.

## Quick Start

```powershell
# 1. Install dependencies (if not already installed)
pip install -r requirements.txt

# 2. Launch the server
python run.py
```

Open **http://127.0.0.1:8000** in your browser.

### Demo Credentials
| Role | Username | Password |
|---|---|---|
| Administrator | `admin` | `FaceMatrix@2026` |
| Faculty Staff | `staff` | `Staff@2026` |

## Complete Feature Suite (12 Modules)
1. **Overview Dashboard** — KPIs, 4 interactive high-DPI canvas charts (daily line, present/absent doughnut, department bar, weekly comparison), recent recognitions, system health, and live Matrix Intelligence widget.
2. **Student Enrollment** — 4-step wizard with duplicate roll validation, informed consent gate + alternative ID attendance opt-in, live webcam/demo/upload multi-sample capture, real 64×64 pixel matrix preview & 128-D embedding extraction.
3. **Biometric Recognition** — Live webcam feed (plus upload & demo simulation fallback), face guide & landmark overlay, scanning beam, cosine similarity `s = E · q`, L2 distance, angle `θ`, Ridge weights `α = (G + λI)⁻¹s`, auto-attendance marking, and recent verifications.
4. **Live Attendance** — Real-time roster with quick Present/Late/Absent manual & alternative-ID fallback buttons.
5. **Student Management** — Search, department filter, profile modal showing stored pixel matrix & embedding snippet, delete with template purge, CSV export.
6. **Attendance History** — Multi-filter log (search, dept, status, date range) showing exact matrix operation notes + CSV export.
7. **Analytics & Reports** — Daily trend, department averages, student consistency leaderboard, <75% alert list, method breakdown, print & CSV export.
8. **Matrix Intelligence Center** — Live diagnostics over SQLite biometric & attendance matrices:
   - Embedding Matrix `E ∈ ℝ^(n×128)` heatmap & row norms
   - Gram Matrix `G = E Eᵀ` symmetry, rank, linear independence, `det(G)`, `log|det(G)|`, condition number `κ(G)`, eigenvalue spectrum, exact 4×4 submatrix inverse
   - Regularized Ridge Inverse `R⁻¹ = (G + λI)⁻¹` & residual check `‖R·R⁻¹ − I‖`
   - SVD / Eigenfaces singular value energy curve
   - Binary Attendance Matrix `A ∈ {0,1}^(n×days)` heatmap & rank
   - Step-by-step walkthrough of the most recent biometric recognition
9. **Matrix Calculator (Module 3 Lab)** — Interactive up to 6×6 calculator with presets and worked step-by-step derivations:
   - Determinant (Laplace cofactor expansion **and** LU/row-echelon pivot product)
   - Minors, Cofactors & Adjoint matrix `adj(A) = Cᵀ` with `A·adj(A) = det(A)·I` verification
   - Matrix Inverse `A⁻¹` via Gauss-Jordan `[A | I] → [I | A⁻¹]` recording every row operation + residual verification
   - Linear system solver `AX = B` via **Cramer's Rule** & **Matrix Inversion**
   - Addition, Subtraction, Scalar Multiplication, Matrix Multiplication, Transpose, RREF/Rank/Nullity, Eigenvalues & Eigenvectors, Properties
10. **Settings** — Tune cosine similarity threshold `τ`, Ridge parameter `λ`, cooldown minutes, auto-mark, and demo data reset.
11. **Privacy & Security** — Informed consent ledger, PBKDF2-HMAC-SHA256 & SHA-256 session token posture, on-device processing summary, and immutable audit log.
12. **Logout** — Server-side session revocation.

## Important Notes
- On first startup, the database (`data/face_matrix.db`) is automatically seeded with **18 clearly-labeled demo students**, synthetic face-matrix templates, and 14 days of attendance records.
- Biometric embeddings are generated locally via deterministic orthonormal QR projection (`W ∈ ℝ^(128×384)`). Zero images leave your machine.
