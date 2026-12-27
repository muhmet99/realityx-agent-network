from fastapi.testclient import TestClient
import main


def owner_headers(client):
    login = client.post("/v1/auth/login", json={
        "username": "ci-owner", "password": "CI-owner-initial-password-123!"
    })
    assert login.status_code == 200
    first = {"Authorization": f"Bearer {login.json()['access_token']}"}
    changed = client.post("/v1/auth/change-password", headers=first, json={
        "current_password": "CI-owner-initial-password-123!",
        "new_password": "CI-owner-final-password-456!",
    })
    assert changed.status_code == 200
    login = client.post("/v1/auth/login", json={
        "username": "ci-owner", "password": "CI-owner-final-password-456!"
    })
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_equipment_routes_are_registered():
    with TestClient(main.app) as client:
        schema = client.get("/openapi.json")
        assert schema.status_code == 200
        paths = schema.json()["paths"]
        assert "/v1/devices" in paths
        assert "/v1/devices/{device_id}/repairs" in paths
        assert "/v1/repairs/{repair_id}" in paths
        assert "/v1/maintenance/due" in paths
        assert "/v1/devices/{device_id}/maintenance-plan" in paths
        assert "/v1/devices/{device_id}/maintenance/complete" in paths


def test_technician_can_update_progress_but_cannot_change_repair_cost():
    with TestClient(main.app) as client:
        owner = owner_headers(client)
        device = client.post("/v1/devices", headers=owner, json={
            "branch_id": 1, "name": "دستگاه آزمون کنترل هزینه"
        })
        assert device.status_code == 201
        repair = client.post(
            f"/v1/devices/{device.json()['id']}/repairs", headers=owner,
            json={"description": "بررسی خرابی دستگاه"}
        )
        assert repair.status_code == 201
        repair_id = repair.json()["id"]

        created = client.post("/v1/auth/users", headers=owner, json={
            "username": "ci-technician",
            "password": "Technician-initial-password-123!",
            "role": "technician", "branch_ids": [1],
        })
        assert created.status_code == 201
        login = client.post("/v1/auth/login", json={
            "username": "ci-technician",
            "password": "Technician-initial-password-123!",
        })
        assert login.status_code == 200
        first = {"Authorization": f"Bearer {login.json()['access_token']}"}
        changed = client.post("/v1/auth/change-password", headers=first, json={
            "current_password": "Technician-initial-password-123!",
            "new_password": "Technician-final-password-456!",
        })
        assert changed.status_code == 200
        login = client.post("/v1/auth/login", json={
            "username": "ci-technician",
            "password": "Technician-final-password-456!",
        })
        technician = {"Authorization": f"Bearer {login.json()['access_token']}"}

        update = client.patch(f"/v1/repairs/{repair_id}", headers=technician, json={
            "status": "in_progress", "cost_toman": 999_999_999,
            "technician_notes": "در حال بررسی"
        })
        assert update.status_code == 200
        assert update.json()["status"] == "in_progress"
        assert update.json()["cost_toman"] == 0

        manager_update = client.patch(f"/v1/repairs/{repair_id}", headers=owner, json={
            "status": "completed", "cost_toman": 185_000,
            "technician_notes": "تعمیر انجام شد"
        })
        assert manager_update.status_code == 200
        assert manager_update.json()["cost_toman"] == 185_000
