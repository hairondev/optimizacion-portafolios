from io import BytesIO
from typing import Annotated

import numpy as np
import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from scipy.optimize import minimize

TRADING_DAYS = 252
MAX_UPLOAD_BYTES = 5 * 1024 * 1024

app = FastAPI(
    title="Portfolio Optimization API",
    max_body_size=MAX_UPLOAD_BYTES,
)


class PortfolioResponse(BaseModel):
    optimal_portfolio: dict[str, float]


def _parse_returns_csv(contents: bytes) -> tuple[pd.DataFrame, list[str]]:
    try:
        frame = pd.read_csv(BytesIO(contents), skipinitialspace=True)
    except (pd.errors.ParserError, UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(
            status_code=400, detail="El archivo no contiene un CSV válido."
        ) from exc

    frame = frame.dropna(axis=1, how="all")

    unnamed_columns = [
        column
        for column in frame.columns
        if str(column).strip().lower().startswith("unnamed:")
    ]
    frame = frame.drop(columns=unnamed_columns)

    if not frame.empty:
        first_column = frame.columns[0]
        first_name = str(first_column).strip().lower()
        numeric_first = pd.to_numeric(frame[first_column], errors="coerce")
        looks_like_date = (
            first_name in {"date", "fecha", "datetime", "timestamp"}
            or numeric_first.isna().sum() > len(frame) * 0.8
        )
        if looks_like_date:
            frame = frame.drop(columns=[first_column])

    for column in frame.columns:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")

    frame = frame.dropna(axis=0, how="all")
    frame = frame.dropna(axis=1, how="all")
    frame = frame.dropna(axis=0, how="any")

    if frame.shape[1] < 2:
        raise HTTPException(
            status_code=400,
            detail="El CSV debe incluir al menos dos columnas de activos.",
        )
    if frame.shape[0] < 2:
        raise HTTPException(
            status_code=400,
            detail="El CSV debe incluir al menos dos observaciones válidas.",
        )

    tickers = [str(column).strip() for column in frame.columns]
    if any(not ticker for ticker in tickers):
        raise HTTPException(
            status_code=400, detail="Todos los activos deben tener un nombre de ticker."
        )
    if len(set(tickers)) != len(tickers):
        raise HTTPException(
            status_code=400, detail="Los nombres de los tickers deben ser únicos."
        )

    values = frame.to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise HTTPException(
            status_code=400, detail="El CSV contiene valores no numéricos o infinitos."
        )

    return frame, tickers


def _optimize_portfolio(
    returns: pd.DataFrame,
    risk_level: float,
    max_weight: float,
) -> tuple[np.ndarray, float]:
    n_assets = returns.shape[1]
    if max_weight * n_assets < 1.0:
        raise HTTPException(
            status_code=422,
            detail="La combinación de max_weight y el número de activos impide invertir el 100%.",
        )

    mean_daily = returns.mean().to_numpy(dtype=float)
    covariance_daily = returns.cov().to_numpy(dtype=float)
    expected_annual = mean_daily * TRADING_DAYS
    covariance_annual = covariance_daily * TRADING_DAYS

    if (
        not np.isfinite(expected_annual).all()
        or not np.isfinite(covariance_annual).all()
    ):
        raise HTTPException(
            status_code=422,
            detail="Los datos no permiten calcular retornos y covarianzas válidos.",
        )

    covariance_annual = (covariance_annual + covariance_annual.T) / 2
    covariance_annual = covariance_annual + np.eye(n_assets) * 1e-12

    initial = np.full(n_assets, 1.0 / n_assets)
    bounds = [(0.0, max_weight) for _ in range(n_assets)]
    constraints = [{"type": "eq", "fun": lambda weights: float(np.sum(weights) - 1.0)}]

    def annual_volatility(weights: np.ndarray) -> float:
        variance = float(weights @ covariance_annual @ weights)
        return float(np.sqrt(max(variance, 0.0)))

    minimum_risk = minimize(
        fun=annual_volatility,
        x0=initial,
        method="SLSQP",
        bounds=bounds,
        constraints=constraints,
        options={"ftol": 1e-12, "maxiter": 1000},
    )
    if not minimum_risk.success:
        raise HTTPException(
            status_code=422,
            detail="No fue posible resolver el portafolio de mínimo riesgo.",
        )

    minimum_volatility = annual_volatility(minimum_risk.x)
    if risk_level < minimum_volatility:
        raise HTTPException(
            status_code=422,
            detail=(
                f"risk_level={risk_level:.6f} está por debajo del riesgo mínimo "
                f"factible ({minimum_volatility:.6f})."
            ),
        )

    risk_constraint = {
        "type": "ineq",
        "fun": lambda weights: risk_level - annual_volatility(weights),
    }

    result = minimize(
        fun=lambda weights: float(-(expected_annual @ weights)),
        x0=minimum_risk.x,
        method="SLSQP",
        bounds=bounds,
        constraints=constraints + [risk_constraint],
        options={"ftol": 1e-12, "maxiter": 1000},
    )

    if not result.success:
        raise HTTPException(
            status_code=422,
            detail="No fue posible encontrar una solución óptima factible.",
        )

    weights = np.asarray(result.x, dtype=float)
    weights[np.abs(weights) < 1e-10] = 0.0

    if abs(weights.sum() - 1.0) > 1e-6:
        raise HTTPException(
            status_code=422,
            detail="La solución no cumple la restricción de inversión total.",
        )

    portfolio_volatility = annual_volatility(weights)
    if portfolio_volatility > risk_level + 1e-7:
        raise HTTPException(
            status_code=422, detail="La solución excede el nivel máximo de riesgo."
        )

    return weights, portfolio_volatility


@app.get("/")
def root() -> dict[str, str]:
    return {"status": "ok", "endpoint": "POST /optimize-portfolio"}


@app.post("/optimize-portfolio", response_model=PortfolioResponse)
def optimize_portfolio(
    file: Annotated[UploadFile, File(description="CSV con retornos diarios")],
    risk_level: Annotated[
        float, Form(gt=0, description="Volatilidad anualizada máxima")
    ],
    max_weight: Annotated[
        float, Form(gt=0, le=1, description="Peso máximo por activo")
    ],
) -> PortfolioResponse:
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=400, detail="El archivo debe tener extensión .csv."
        )

    contents = file.file.read(MAX_UPLOAD_BYTES + 1)
    if not contents:
        raise HTTPException(status_code=400, detail="El archivo CSV está vacío.")
    if len(contents) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413, detail="El archivo CSV excede el límite de 5 MB."
        )

    returns, tickers = _parse_returns_csv(contents)
    weights, _ = _optimize_portfolio(returns, risk_level, max_weight)

    rounded_weights = {
        ticker: round(float(weight), 12)
        for ticker, weight in zip(tickers, weights, strict=True)
        if weight > 1e-10
    }

    return PortfolioResponse(optimal_portfolio=rounded_weights)

