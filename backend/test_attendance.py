from fastapi.testclient import TestClient
import main


def test_attendance_routes_are_registered():
    with TestClient(main.app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        paths = response.json()["paths"]
        assert "/v1/attendance/geofence" in paths
        assert "/v1/attendance/events" in paths
        assert "/v1/attendance/me" in paths
