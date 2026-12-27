from fastapi.testclient import TestClient
import main


def test_inventory_valuation_and_repair_parts_routes_are_registered():
    with TestClient(main.app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        paths = response.json()["paths"]
        assert "/v1/inventory/valuation" in paths
        assert "/v1/repairs/{repair_id}/parts" in paths
