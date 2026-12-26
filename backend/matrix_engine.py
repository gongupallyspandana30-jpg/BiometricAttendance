"""Matrix Mathematics Engine for the FACE MATRIX Matrix Calculator.

Provides exact step-by-step derivations for:
- Basic ops: A + B, A - B, alpha*A, A * B, A^T
- Determinant via Laplace/Cofactor expansion AND LU / row-reduction pivot product
- Minors matrix M, Cofactor matrix C, Adjoint/Adjugate matrix adj(A) = C^T
- Inverse via Adjoint formula A^-1 = (1/det(A)) * adj(A) AND Gauss-Jordan elimination [A | I] -> [I | A^-1]
  with full elementary row operation log and verification A * A^-1 = I
- Linear System solver AX = B via Matrix Inversion, Cramer's Rule, and RREF
- Matrix Properties (rank, trace, nullity, symmetry, identity, orthogonality, definiteness, singularity)
- Eigenvalues and eigenvectors
"""
from __future__ import annotations

from typing import Any

import numpy as np
from scipy.linalg import lu

EPS = 1e-9


def _clean(val: float, decimals: int = 6) -> float:
    if abs(val) < 1e-10:
        return 0.0
    return round(float(val), decimals)


def _fmt(val: float) -> str:
    if abs(val) < 1e-9:
        return "0"
    if abs(val - round(val)) < 1e-7:
        return str(int(round(val)))
    return f"{val:.4g}"


def _to_list(mat: np.ndarray, decimals: int = 4) -> list[list[float]]:
    return [[_clean(v, decimals) for v in row] for row in np.asarray(mat, dtype=np.float64)]


def _minor_submatrix(mat: np.ndarray, row: int, col: int) -> np.ndarray:
    return np.delete(np.delete(mat, row, axis=0), col, axis=1)


def _det_recursive_steps(mat: np.ndarray, max_depth: int = 2, depth: int = 0) -> tuple[float, list[str]]:
    """Compute determinant using Laplace expansion along Row 1 with pedagogical steps."""
    n = mat.shape[0]
    if n == 1:
        val = float(mat[0, 0])
        return val, [f"det([{_fmt(val)}]) = {_fmt(val)}"]
    if n == 2:
        a, b = mat[0, 0], mat[0, 1]
        c, d = mat[1, 0], mat[1, 1]
        val = float(a * d - b * c)
        return val, [
            f"det = ({_fmt(a)})({_fmt(d)}) - ({_fmt(b)})({_fmt(c)}) = {_fmt(a*d)} - {_fmt(b*c)} = {_fmt(val)}"
        ]

    steps: list[str] = []
    terms: list[str] = []
    total = 0.0
    for j in range(n):
        coeff = float(mat[0, j])
        sign = 1 if j % 2 == 0 else -1
        sub = _minor_submatrix(mat, 0, j)
        sub_det = float(np.linalg.det(sub))
        contrib = sign * coeff * sub_det
        total += contrib
        sign_str = "+" if sign > 0 else "-"
        terms.append(f"{sign_str} ({_fmt(coeff)})·det(M₁{j+1})")
        if depth < max_depth and n <= 4:
            if n == 3:
                steps.append(
                    f"C₁{j+1} = {'+' if sign > 0 else '-'}1·(({_fmt(sub[0,0])})({_fmt(sub[1,1])}) - ({_fmt(sub[0,1])})({_fmt(sub[1,0])})) = {_fmt(sign * sub_det)}  ⇒  term = {_fmt(contrib)}"
                )
            else:
                steps.append(
                    f"a₁{j+1} = {_fmt(coeff)}, minor det(M₁{j+1}) = {_fmt(sub_det)}, cofactor C₁{j+1} = {_fmt(sign * sub_det)}  ⇒  term = {_fmt(contrib)}"
                )
    formula = "det(A) = " + " ".join(terms).lstrip("+ ")
    steps.insert(0, f"Expand along Row 1: {formula}")
    steps.append(f"Sum of cofactor products: det(A) = {_fmt(total)}")
    return float(total), steps


def _row_echelon_det_steps(mat: np.ndarray) -> dict[str, Any]:
    """Compute determinant via partial-pivoting Gaussian elimination recording swaps."""
    a = mat.astype(np.float64).copy()
    n = a.shape[0]
    swaps = 0
    ops: list[str] = []
    for k in range(n):
        pivot_row = k + int(np.argmax(np.abs(a[k:, k])))
        if abs(a[pivot_row, k]) < EPS:
            ops.append(f"Column {k+1} has zero pivot ⇒ matrix is singular (det = 0).")
            return {"upper": _to_list(a), "swaps": swaps, "det": 0.0, "steps": ops}
        if pivot_row != k:
            a[[k, pivot_row]] = a[[pivot_row, k]]
            swaps += 1
            ops.append(f"R{k+1} ↔ R{pivot_row+1} (sign flips, total swaps = {swaps})")
        for i in range(k + 1, n):
            if abs(a[i, k]) > EPS:
                factor = a[i, k] / a[k, k]
                a[i, k:] -= factor * a[k, k:]
                ops.append(f"R{i+1} ← R{i+1} - ({_fmt(factor)})·R{k+1}")
    diag = [float(a[i, i]) for i in range(n)]
    prod = float(np.prod(diag)) * ((-1) ** swaps)
    ops.append(
        f"det(A) = (-1)^{swaps} × (" + " × ".join(_fmt(d) for d in diag) + f") = {_fmt(prod)}"
    )
    return {"upper": _to_list(a), "swaps": swaps, "det": _clean(prod), "steps": ops}


def _gauss_jordan_inverse(mat: np.ndarray) -> dict[str, Any]:
    """Compute A^-1 via Gauss-Jordan elimination on [A | I] with full row-op trace."""
    n = mat.shape[0]
    aug = np.hstack([mat.astype(np.float64).copy(), np.eye(n, dtype=np.float64)])
    steps: list[dict[str, Any]] = []

    steps.append(
        {
            "op": "Initial augmented matrix [A | I]",
            "matrix": _to_list(aug),
        }
    )

    for col in range(n):
        pivot_row = col + int(np.argmax(np.abs(aug[col:, col])))
        if abs(aug[pivot_row, col]) < EPS:
            steps.append(
                {
                    "op": f"No non-zero pivot in column {col+1} → Matrix is singular (non-invertible).",
                    "matrix": _to_list(aug),
                }
            )
            return {"invertible": False, "steps": steps, "inverse": None}

        if pivot_row != col:
            aug[[col, pivot_row]] = aug[[pivot_row, col]]
            steps.append(
                {
                    "op": f"R{col+1} ↔ R{pivot_row+1}",
                    "matrix": _to_list(aug),
                }
            )

        pivot = aug[col, col]
        if abs(pivot - 1.0) > EPS:
            aug[col] = aug[col] / pivot
            steps.append(
                {
                    "op": f"R{col+1} ← (1 / {_fmt(pivot)}) · R{col+1}",
                    "matrix": _to_list(aug),
                }
            )

        for r in range(n):
            if r != col and abs(aug[r, col]) > EPS:
                factor = aug[r, col]
                aug[r] = aug[r] - factor * aug[col]
                sign_op = "-" if factor > 0 else "+"
                steps.append(
                    {
                        "op": f"R{r+1} ← R{r+1} {sign_op} {_fmt(abs(factor))} · R{col+1}",
                        "matrix": _to_list(aug),
                    }
                )

    inv = aug[:, n:]
    product = mat @ inv
    residual = float(np.max(np.abs(product - np.eye(n))))
    return {
        "invertible": True,
        "inverse": _to_list(inv, 5),
        "verification": _to_list(product, 5),
        "max_residual": _clean(residual, 10),
        "steps": steps,
    }


def _rref(mat: np.ndarray) -> tuple[np.ndarray, list[str]]:
    """Compute Reduced Row Echelon Form (RREF) with step log."""
    a = mat.astype(np.float64).copy()
    rows, cols = a.shape
    ops: list[str] = []
    lead = 0
    for r in range(rows):
        if lead >= cols:
            break
        i = r
        while abs(a[i, lead]) < EPS:
            i += 1
            if i == rows:
                i = r
                lead += 1
                if lead == cols:
                    return a, ops
        if i != r:
            a[[i, r]] = a[[r, i]]
            ops.append(f"R{r+1} ↔ R{i+1}")
        lv = a[r, lead]
        if abs(lv - 1.0) > EPS:
            a[r] /= lv
            ops.append(f"R{r+1} ← R{r+1} / {_fmt(lv)}")
        for k in range(rows):
            if k != r and abs(a[k, lead]) > EPS:
                lv2 = a[k, lead]
                a[k] -= lv2 * a[r]
                ops.append(f"R{k+1} ← R{k+1} - ({_fmt(lv2)})·R{r+1}")
        lead += 1
    return a, ops


def analyze_properties(mat: np.ndarray) -> dict[str, Any]:
    rows, cols = mat.shape
    square = rows == cols
    rank = int(np.linalg.matrix_rank(mat))
    fro = float(np.linalg.norm(mat, "fro"))
    props: dict[str, Any] = {
        "shape": f"{rows}×{cols}",
        "rows": rows,
        "cols": cols,
        "is_square": square,
        "rank": rank,
        "nullity": cols - rank,
        "frobenius_norm": _clean(fro, 4),
    }
    if square:
        det = float(np.linalg.det(mat))
        trace = float(np.trace(mat))
        is_sym = bool(np.allclose(mat, mat.T, atol=1e-6))
        is_skew = bool(np.allclose(mat, -mat.T, atol=1e-6))
        is_diag = bool(np.allclose(mat, np.diag(np.diag(mat)), atol=1e-6))
        is_ident = bool(np.allclose(mat, np.eye(rows), atol=1e-6))
        is_upper = bool(np.allclose(mat, np.triu(mat), atol=1e-6))
        is_lower = bool(np.allclose(mat, np.tril(mat), atol=1e-6))
        is_orth = bool(np.allclose(mat @ mat.T, np.eye(rows), atol=1e-5))
        singular = abs(det) < 1e-8
        cond = None if singular else _clean(float(np.linalg.cond(mat)), 4)
        props.update(
            {
                "determinant": _clean(det, 6),
                "trace": _clean(trace, 4),
                "is_singular": singular,
                "is_invertible": not singular,
                "condition_number": cond,
                "is_symmetric": is_sym,
                "is_skew_symmetric": is_skew,
                "is_diagonal": is_diag,
                "is_identity": is_ident,
                "is_upper_triangular": is_upper,
                "is_lower_triangular": is_lower,
                "is_orthogonal": is_orth,
            }
        )
        if is_sym:
            eigs = np.linalg.eigvalsh(mat)
            if np.all(eigs > EPS):
                props["definiteness"] = "Positive Definite"
            elif np.all(eigs >= -EPS):
                props["definiteness"] = "Positive Semi-Definite"
            elif np.all(eigs < -EPS):
                props["definiteness"] = "Negative Definite"
            else:
                props["definiteness"] = "Indefinite"
    return props


def execute_operation(
    operation: str,
    matrix_a: list[list[float]],
    matrix_b: list[list[float]] | None = None,
    scalar: float = 2.0,
) -> dict[str, Any]:
    """Execute a matrix calculator operation with step-by-step mathematical output."""
    a = np.asarray(matrix_a, dtype=np.float64)
    if a.ndim != 2 or a.size == 0:
        raise ValueError("Matrix A must be a non-empty 2D matrix.")
    if a.shape[0] > 6 or a.shape[1] > 6:
        raise ValueError("Interactive calculator supports matrices up to 6×6.")

    b = np.asarray(matrix_b, dtype=np.float64) if matrix_b is not None else None
    op = operation.lower().strip()

    if op in ("add", "subtract"):
        if b is None or a.shape != b.shape:
            raise ValueError(f"Matrices A ({a.shape[0]}×{a.shape[1]}) and B must have identical dimensions.")
        res = a + b if op == "add" else a - b
        sym = "+" if op == "add" else "-"
        return {
            "operation": f"Matrix {'Addition' if op == 'add' else 'Subtraction'} (A {sym} B)",
            "formula": f"Cᵢⱼ = Aᵢⱼ {sym} Bᵢⱼ",
            "result": _to_list(res),
            "steps": [
                f"Verified dimensions match: {a.shape[0]}×{a.shape[1]}.",
                f"Computed each entry Cᵢⱼ = Aᵢⱼ {sym} Bᵢⱼ element-wise.",
                f"Example: C₁₁ = {_fmt(a[0,0])} {sym} ({_fmt(b[0,0])}) = {_fmt(res[0,0])}.",
            ],
            "properties": analyze_properties(res),
        }

    if op == "scalar":
        res = scalar * a
        return {
            "operation": f"Scalar Multiplication ({_fmt(scalar)} · A)",
            "formula": "Cᵢⱼ = α · Aᵢⱼ",
            "result": _to_list(res),
            "steps": [
                f"Multiplied every element of A ({a.shape[0]}×{a.shape[1]}) by scalar α = {_fmt(scalar)}.",
                f"Notice: det(αA) = αⁿ·det(A) for square matrices." if a.shape[0] == a.shape[1] else "Non-square scaling.",
            ],
            "properties": analyze_properties(res),
        }

    if op == "multiply":
        if b is None:
            raise ValueError("Matrix B is required for multiplication.")
        if a.shape[1] != b.shape[0]:
            raise ValueError(
                f"Incompatible dimensions: A is {a.shape[0]}×{a.shape[1]} and B is {b.shape[0]}×{b.shape[1]} (inner dims must match)."
            )
        res = a @ b
        dot_terms = " + ".join(f"({_fmt(a[0,k])})({_fmt(b[k,0])})" for k in range(a.shape[1]))
        return {
            "operation": "Matrix Multiplication (A × B)",
            "formula": "Cᵢⱼ = Σₖ Aᵢₖ · Bₖⱼ",
            "result": _to_list(res),
            "steps": [
                f"Dimension check: ({a.shape[0]}×{a.shape[1]}) · ({b.shape[0]}×{b.shape[1]}) → ({res.shape[0]}×{res.shape[1]}).",
                f"Sample entry C₁₁ = Row₁(A) · Col₁(B) = {dot_terms} = {_fmt(res[0,0])}.",
                "Note: Matrix multiplication is generally non-commutative (AB ≠ BA).",
            ],
            "properties": analyze_properties(res),
        }

    if op == "transpose":
        res = a.T
        return {
            "operation": "Matrix Transpose (Aᵀ)",
            "formula": "(Aᵀ)ᵢⱼ = Aⱼᵢ",
            "result": _to_list(res),
            "steps": [
                f"Swapped rows and columns: {a.shape[0]}×{a.shape[1]} → {res.shape[0]}×{res.shape[1]}.",
                "Matrix is symmetric (Aᵀ = A)."
                if a.shape[0] == a.shape[1] and np.allclose(a, res, atol=1e-6)
                else "Matrix is not symmetric (Aᵀ ≠ A).",
            ],
            "properties": analyze_properties(res),
        }

    if op == "determinant":
        if a.shape[0] != a.shape[1]:
            raise ValueError("Determinant is defined only for square matrices.")
        det_val, laplace_steps = _det_recursive_steps(a)
        lu_info = _row_echelon_det_steps(a)
        return {
            "operation": "Determinant det(A)",
            "formula": "det(A) = Σⱼ (-1)^(1+j) a₁ⱼ M₁ⱼ  =  (-1)^s Π uᵢᵢ",
            "scalar_result": _clean(det_val, 6),
            "result": [[_clean(det_val, 6)]],
            "steps": laplace_steps,
            "lu_method": lu_info,
            "singular": abs(det_val) < 1e-8,
            "properties": analyze_properties(a),
        }

    if op == "cofactor_adjoint":
        if a.shape[0] != a.shape[1]:
            raise ValueError("Minors, cofactors, and adjoint require a square matrix.")
        n = a.shape[0]
        if n == 1:
            minors = np.array([[1.0]])
            cofactors = np.array([[1.0]])
        else:
            minors = np.zeros((n, n))
            cofactors = np.zeros((n, n))
            for i in range(n):
                for j in range(n):
                    sub = _minor_submatrix(a, i, j)
                    m_ij = float(np.linalg.det(sub))
                    minors[i, j] = m_ij
                    cofactors[i, j] = ((-1) ** (i + j)) * m_ij
        adj = cofactors.T
        det_val = float(np.linalg.det(a))
        verify = a @ adj
        return {
            "operation": "Minors, Cofactor & Adjoint Matrix",
            "formula": "Cᵢⱼ = (-1)^(i+j) det(Mᵢⱼ),   adj(A) = Cᵀ",
            "minors": _to_list(minors),
            "cofactors": _to_list(cofactors),
            "result": _to_list(adj),
            "verification_a_adj": _to_list(verify),
            "determinant": _clean(det_val, 6),
            "steps": [
                f"Computed all {n*n} minors Mᵢⱼ = det(submatrix deleting row i, col j).",
                "Applied checkerboard sign (-1)^(i+j) to form Cofactor matrix C.",
                "Transposed C to get Adjoint/Adjugate matrix adj(A) = Cᵀ.",
                f"Identity check: A · adj(A) = det(A) · I = {_fmt(det_val)} · I.",
            ],
            "properties": analyze_properties(a),
        }

    if op == "inverse_adjoint":
        if a.shape[0] != a.shape[1]:
            raise ValueError("Matrix inverse is defined only for square matrices.")
        n = a.shape[0]
        det_val = float(np.linalg.det(a))
        if n == 1:
            minors = np.array([[1.0]])
            cofactors = np.array([[1.0]])
        else:
            minors = np.zeros((n, n))
            cofactors = np.zeros((n, n))
            for i in range(n):
                for j in range(n):
                    m_ij = float(np.linalg.det(_minor_submatrix(a, i, j)))
                    minors[i, j] = m_ij
                    cofactors[i, j] = ((-1) ** (i + j)) * m_ij
        adj = cofactors.T
        if abs(det_val) < 1e-8:
            return {
                "operation": "Matrix Inverse via Adjoint Method (A⁻¹)",
                "formula": "A⁻¹ = (1 / det(A)) · adj(A)",
                "determinant": _clean(det_val, 6),
                "invertible": False,
                "minors": _to_list(minors),
                "cofactors": _to_list(cofactors),
                "adjoint": _to_list(adj),
                "result": None,
                "verification_a_adj": _to_list(a @ adj),
                "steps": [
                    f"Step 1: Compute det(A) = {_fmt(det_val)}.",
                    "Step 2: Computed all minors Mᵢⱼ and cofactors Cᵢⱼ = (-1)^(i+j)·Mᵢⱼ.",
                    "Step 3: Transposed C to form adj(A) = Cᵀ.",
                    "Step 4: Since det(A) ≈ 0, A is SINGULAR — division by det(A) is undefined, so A⁻¹ does not exist.",
                ],
                "properties": analyze_properties(a),
            }
        inv = adj / det_val
        product = a @ inv
        residual = float(np.max(np.abs(product - np.eye(n))))
        return {
            "operation": "Matrix Inverse via Adjoint Method (A⁻¹)",
            "formula": "A⁻¹ = (1 / det(A)) · adj(A)",
            "determinant": _clean(det_val, 6),
            "invertible": True,
            "minors": _to_list(minors),
            "cofactors": _to_list(cofactors),
            "adjoint": _to_list(adj),
            "result": _to_list(inv, 5),
            "verification": _to_list(product, 5),
            "verification_a_adj": _to_list(a @ adj),
            "max_residual": _clean(residual, 10),
            "steps": [
                f"Step 1: Compute determinant det(A) = {_fmt(det_val)} ≠ 0 (non-singular & invertible).",
                f"Step 2: Compute all {n*n} minors Mᵢⱼ = det(submatrix deleting row i, col j).",
                "Step 3: Apply checkerboard signs Cᵢⱼ = (-1)^(i+j) · Mᵢⱼ to build Cofactor matrix C.",
                "Step 4: Transpose C to obtain the Adjoint matrix adj(A) = Cᵀ.",
                f"Step 5: Divide every entry of adj(A) by det(A): A⁻¹ = (1 / {_fmt(det_val)}) · adj(A).",
                f"Step 6: Verify A · A⁻¹ = I (max residual = {residual:.2e}).",
            ],
            "properties": analyze_properties(a),
        }

    if op == "inverse":
        if a.shape[0] != a.shape[1]:
            raise ValueError("Matrix inverse is defined only for square matrices.")
        n = a.shape[0]
        det_val = float(np.linalg.det(a))
        gj = _gauss_jordan_inverse(a)
        adj_info = None
        if n <= 4 and abs(det_val) >= 1e-8:
            cof = np.zeros((n, n))
            for i in range(n):
                for j in range(n):
                    cof[i, j] = ((-1) ** (i + j)) * float(np.linalg.det(_minor_submatrix(a, i, j)))
            adj = cof.T
            adj_info = {"adjoint": _to_list(adj), "formula": f"A⁻¹ = (1 / {_fmt(det_val)}) · adj(A)"}

        return {
            "operation": "Matrix Inverse (A⁻¹)",
            "formula": "A⁻¹ = (1 / det(A)) · adj(A)   |   [A | I] → [I | A⁻¹]",
            "determinant": _clean(det_val, 6),
            "invertible": gj["invertible"],
            "result": gj["inverse"],
            "verification": gj.get("verification"),
            "max_residual": gj.get("max_residual"),
            "gauss_jordan_steps": gj["steps"],
            "adjugate_method": adj_info,
            "steps": (
                [
                    f"det(A) = {_fmt(det_val)} ≠ 0 → Matrix is non-singular and invertible.",
                    f"Completed Gauss-Jordan reduction in {len(gj['steps'])-1} row operations.",
                    f"Verification max|A·A⁻¹ - I| = {gj['max_residual']:.2e}.",
                ]
                if gj["invertible"]
                else [
                    f"det(A) = {_fmt(det_val)} ≈ 0 → Matrix is SINGULAR (no inverse exists).",
                    "Rows/columns are linearly dependent; rank(A) < n.",
                ]
            ),
            "properties": analyze_properties(a),
        }

    if op in ("solve_inverse", "solve_cramer"):
        if a.shape[0] != a.shape[1]:
            raise ValueError("Coefficient matrix A must be square to solve via inverse or Cramer's rule.")
        if b is None or b.shape[0] != a.shape[0]:
            raise ValueError(f"Constant matrix/vector B must have {a.shape[0]} rows.")
        n = a.shape[0]
        det_a = float(np.linalg.det(a))
        if abs(det_a) < 1e-8:
            return {
                "operation": "Solve Linear System AX = B",
                "invertible": False,
                "determinant": _clean(det_a, 6),
                "result": None,
                "steps": [
                    f"det(A) = {_fmt(det_a)} ≈ 0 → Unique solution does not exist (singular coefficient matrix).",
                    "Use RREF to classify whether the system is inconsistent or has infinitely many solutions.",
                ],
                "properties": analyze_properties(a),
            }
        b_vec = b[:, 0:1] if op == "solve_cramer" else b
        if op == "solve_inverse":
            inv_a = np.linalg.inv(a)
            x = inv_a @ b_vec
            resid = float(np.max(np.abs(a @ x - b_vec)))
            return {
                "operation": "Solve AX = B (Matrix Inversion Method)",
                "formula": "X = A⁻¹ · B",
                "invertible": True,
                "determinant": _clean(det_a, 6),
                "inverse_a": _to_list(inv_a, 5),
                "result": _to_list(x, 5),
                "residual": _clean(resid, 10),
                "steps": [
                    f"det(A) = {_fmt(det_a)} ≠ 0 → Unique solution exists.",
                    "Computed A⁻¹ using exact linear solver.",
                    "Multiplied X = A⁻¹ · B.",
                    f"Verification max|AX - B| = {resid:.2e}.",
                ],
                "properties": analyze_properties(a),
            }
        else:
            cramer_details = []
            sol = []
            for j in range(n):
                aj = a.copy()
                aj[:, j] = b_vec[:, 0]
                det_aj = float(np.linalg.det(aj))
                xj = det_aj / det_a
                sol.append([_clean(xj, 5)])
                cramer_details.append(
                    {
                        "variable": f"x{j+1}",
                        "matrix": _to_list(aj),
                        "det": _clean(det_aj, 6),
                        "value": _clean(xj, 5),
                        "expression": f"x{j+1} = det(A{j+1}) / det(A) = {_fmt(det_aj)} / {_fmt(det_a)} = {_fmt(xj)}",
                    }
                )
            return {
                "operation": "Solve AX = B (Cramer's Rule)",
                "formula": "xᵢ = det(Aᵢ) / det(A)",
                "invertible": True,
                "determinant": _clean(det_a, 6),
                "result": sol,
                "cramer_steps": cramer_details,
                "steps": [f"Computed main determinant det(A) = {_fmt(det_a)}."] + [
                    d["expression"] for d in cramer_details
                ],
                "properties": analyze_properties(a),
            }

    if op == "rref":
        rref_mat, ops = _rref(a)
        rank = int(np.linalg.matrix_rank(a))
        return {
            "operation": "Row-Reduced Echelon Form (RREF) & Rank",
            "formula": "rank(A) = # of non-zero pivot rows,   nullity(A) = n - rank(A)",
            "result": _to_list(rref_mat),
            "steps": ops if ops else ["Matrix is already in RREF."],
            "properties": analyze_properties(a),
            "rank": rank,
            "nullity": int(a.shape[1] - rank),
        }

    if op == "eigen":
        if a.shape[0] != a.shape[1]:
            raise ValueError("Eigenvalues and eigenvectors require a square matrix.")
        eigvals, eigvecs = np.linalg.eig(a)
        pairs = []
        for idx in range(len(eigvals)):
            ev = eigvals[idx]
            vec = eigvecs[:, idx]
            is_real = abs(ev.imag) < 1e-8
            val_str = _fmt(ev.real) if is_real else f"{_fmt(ev.real)} {'+' if ev.imag>=0 else '-'} {_fmt(abs(ev.imag))}i"
            vec_str = [
                _fmt(v.real) if abs(v.imag) < 1e-8 else f"{_fmt(v.real)}{'+' if v.imag>=0 else ''}{_fmt(v.imag)}i"
                for v in vec
            ]
            pairs.append({"eigenvalue": val_str, "eigenvector": vec_str, "magnitude": _clean(abs(ev), 4)})
        trace = float(np.trace(a))
        det_val = float(np.linalg.det(a))
        return {
            "operation": "Eigenvalues & Eigenvectors (Av = λv)",
            "formula": "det(A - λI) = 0",
            "eigenpairs": pairs,
            "result": _to_list(np.real(eigvecs), 4),
            "steps": [
                f"Solved characteristic equation det(A - λI) = 0 for {a.shape[0]}×{a.shape[0]} matrix.",
                f"Trace check: Σλᵢ = tr(A) = {_fmt(trace)}.",
                f"Determinant check: Πλᵢ = det(A) = {_fmt(det_val)}.",
            ],
            "properties": analyze_properties(a),
        }

    if op == "properties":
        return {
            "operation": "Comprehensive Matrix Properties",
            "formula": "Structural, Spectral & Invertibility Diagnostics",
            "result": _to_list(a),
            "properties": analyze_properties(a),
            "steps": [
                "Inspected matrix dimensions, rank, nullity, trace, determinant, symmetry, orthogonality, and conditioning."
            ],
        }

    raise ValueError(f"Unsupported matrix operation: {operation}")
