from fastapi.testclient import TestClient
import main


def test_cash_session_routes_are_registered():
    with TestClient(main.app) as client:
        schema = client.get("/openapi.json")
        assert schema.status_code == 200
        paths = schema.json()["paths"]
        assert "/v1/cash-sessions/open" in paths
        assert "/v1/cash-sessions/{session_id}/close" in paths
        assert "/v1/cash-sessions" in paths
