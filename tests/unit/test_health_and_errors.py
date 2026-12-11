from fastapi.testclient import TestClient

from bestchoice.core.db import get_db
from bestchoice.core.errors import AppError
from bestchoice.main import create_app


class _HealthySession:
    async def execute(self, _stmt):
        class _Scalar:
            def scalar(self) -> int:
                return 1

        return _Scalar()


class _BrokenSession:
    async def execute(self, _stmt):
        raise RuntimeError("db down")


def test_health_live() -> None:
    app = create_app()
    client = TestClient(app)
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert "X-Request-ID" in response.headers


def test_health_ready_ok() -> None:
    app = create_app()

    async def _override():
        yield _HealthySession()

    app.dependency_overrides[get_db] = _override
    client = TestClient(app)
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "up"}


def test_health_ready_unavailable() -> None:
    app = create_app()

    async def _override():
        yield _BrokenSession()

    app.dependency_overrides[get_db] = _override
    client = TestClient(app)
    response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "down"}


def test_app_error_returns_rfc7807_problem_detail() -> None:
    app = create_app()

    @app.get("/boom")
    async def boom() -> None:
        raise AppError(
            code="component_not_found",
            title="Component Not Found",
            detail="CPU 123 was not found.",
            status_code=404,
        )

    client = TestClient(app)
    response = client.get("/boom")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["code"] == "component_not_found"
    assert body["title"] == "Component Not Found"
    assert body["status"] == 404
    assert body["instance"] == "/boom"


def test_validation_error_returns_rfc7807_problem_detail() -> None:
    app = create_app()

    @app.get("/items/{item_id}")
    async def read_item(item_id: int) -> dict[str, int]:
        return {"item_id": item_id}

    client = TestClient(app)
    response = client.get("/items/not-an-int")
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["code"] == "validation_error"
    assert body["status"] == 422
    assert isinstance(body["errors"], list)
