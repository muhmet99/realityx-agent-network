from fastapi.testclient import TestClient
import main


def test_inventory_stock_movements_are_branch_scoped():
    with TestClient(main.app) as client:
        login = client.post("/v1/auth/login", json={
            "username": "ci-owner",
            "password": "CI-owner-initial-password-123!",
        })
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        changed = client.post("/v1/auth/change-password", headers=headers, json={
            "current_password": "CI-owner-initial-password-123!",
            "new_password": "CI-owner-final-password-456!",
        })
        assert changed.status_code == 200
        login = client.post("/v1/auth/login", json={
            "username": "ci-owner", "password": "CI-owner-final-password-456!"
        })
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        incoming = client.post("/v1/inventory/adjustments", headers=headers, json={
            "branch_id": 1, "item_name": "کاغذ A4", "unit": "بسته",
            "movement_type": "in", "quantity": 10,
        })
        assert incoming.status_code == 201
        assert incoming.json()["quantity"] == 10

        outgoing = client.post("/v1/inventory/adjustments", headers=headers, json={
            "branch_id": 1, "item_name": "کاغذ A4", "unit": "بسته",
            "movement_type": "out", "quantity": 3,
        })
        assert outgoing.status_code == 201
        assert outgoing.json()["quantity"] == 7

        insufficient = client.post("/v1/inventory/adjustments", headers=headers, json={
            "branch_id": 1, "item_name": "کاغذ A4", "unit": "بسته",
            "movement_type": "out", "quantity": 8,
        })
        assert insufficient.status_code == 409

        stock = client.get("/v1/inventory", headers=headers, params={"branch_id": 1})
        assert stock.status_code == 200
        assert stock.json()["items"][0]["quantity"] == 7
