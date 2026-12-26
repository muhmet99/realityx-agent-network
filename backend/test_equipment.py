from fastapi.testclient import TestClient
import main


def test_equipment_routes_are_registered():
    with TestClient(main.app) as client:
        schema = client.get("/openapi.json")
        assert schema.status_code == 200
        paths = schema.json()["paths"]
        assert "/v1/devices" in paths
        assert "/v1/devices/{device_id}/repairs" in paths
        assert "/v1/repairs/{repair_id}" in paths
