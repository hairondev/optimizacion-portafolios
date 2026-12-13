from pathlib import Path

from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_root() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_optimize_portfolio_with_sample_csv() -> None:
    csv_path = Path(__file__).parent / "docs" / "returns.csv"

    with csv_path.open("rb") as csv_file:
        response = client.post(
            "/optimize-portfolio",
            files={"file": ("returns.csv", csv_file, "text/csv")},
            data={"risk_level": "1.0", "max_weight": "0.15"},
        )

    assert response.status_code == 200
    portfolio = response.json()["optimal_portfolio"]
    assert portfolio
    assert abs(sum(portfolio.values()) - 1.0) < 1e-6
    assert all(0.0 <= weight <= 0.15 for weight in portfolio.values())


def test_optimize_portfolio_rejects_non_csv() -> None:
    response = client.post(
        "/optimize-portfolio",
        files={"file": ("returns.txt", b"a,b\n1,2\n", "text/plain")},
        data={"risk_level": "1.0", "max_weight": "0.15"},
    )

    assert response.status_code == 400


def test_optimize_portfolio_rejects_empty_csv() -> None:
    response = client.post(
        "/optimize-portfolio",
        files={"file": ("returns.csv", b"", "text/csv")},
        data={"risk_level": "1.0", "max_weight": "0.15"},
    )

    assert response.status_code == 400


def test_optimize_portfolio_rejects_too_many_assets_for_max_weight() -> None:
    csv_content = b",A,B\n2026-01-01,0.01,0.02\n2026-01-02,-0.01,0.03\n"

    response = client.post(
        "/optimize-portfolio",
        files={"file": ("returns.csv", csv_content, "text/csv")},
        data={"risk_level": "1.0", "max_weight": "0.4"},
    )

    assert response.status_code == 422


def test_optimize_portfolio_rejects_risk_below_minimum() -> None:
    csv_content = b",A,B\n2026-01-01,0.01,0.02\n2026-01-02,-0.01,0.03\n"

    response = client.post(
        "/optimize-portfolio",
        files={"file": ("returns.csv", csv_content, "text/csv")},
        data={"risk_level": "0.000000000001", "max_weight": "1.0"},
    )

    assert response.status_code == 422
