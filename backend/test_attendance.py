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
        assert "/v1/attendance/shifts" in paths
        assert "/v1/attendance/staff" in paths
        assert "/v1/attendance/leaves" in paths
        assert "/v1/attendance/leaves/{leave_id}" in paths
        assert "/v1/attendance/timesheet" in paths
        assert "/v1/payroll/compensation" in paths
        assert "/v1/payroll/generate" in paths
        assert "/v1/payroll" in paths
        assert "/v1/payroll/me" in paths
        assert "/v1/payroll/{payroll_id}/paid" in paths
        assert "/v1/assistant/commands/preview" in paths
        assert "/v1/assistant/commands/{command_id}/confirm" in paths
        assert "/v1/orders" in paths
        assert "/v1/services" in paths
        assert "/v1/services/{service_id}" in paths
        assert "put" in paths["/v1/services/{service_id}"]
        assert "/v1/orders/{order_id}/receipt" in paths
        assert "/v1/inventory/stocktakes" in paths

from attendance import distance_m


def test_geofence_distance_calculation():
    assert distance_m(48.0, 7.0, 48.0, 7.0) == 0
    assert 100 < distance_m(48.0, 7.0, 48.001, 7.0) < 120
