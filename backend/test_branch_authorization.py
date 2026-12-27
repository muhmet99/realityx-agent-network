from fastapi.testclient import TestClient

import main


def _login(client, username, password):
    response = client.post("/v1/auth/login", json={
        "username": username,
        "password": password,
    })
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_branch_manager_cannot_read_or_mutate_an_unassigned_branch():
    """Branch authorization is enforced by the API, not only by Android navigation."""
    with TestClient(main.app) as client:
        initial = _login(client, "ci-owner", "CI-owner-initial-password-123!")
        changed = client.post("/v1/auth/change-password", headers=initial, json={
            "current_password": "CI-owner-initial-password-123!",
            "new_password": "CI-owner-final-password-456!",
        })
        assert changed.status_code == 200, changed.text
        owner = _login(client, "ci-owner", "CI-owner-final-password-456!")

        created = client.post("/v1/auth/users", headers=owner, json={
            "username": "scope.manager",
            "password": "Scope-manager-password-123!",
            "role": "branch_manager",
            "branch_ids": [1],
        })
        assert created.status_code == 201, created.text
        manager = _login(client, "scope.manager", "Scope-manager-password-123!")

        allowed = client.get("/v1/inventory", headers=manager, params={"branch_id": 1})
        assert allowed.status_code == 200, allowed.text

        denied_read = client.get("/v1/inventory", headers=manager, params={"branch_id": 2})
        assert denied_read.status_code == 403, denied_read.text

        denied_write = client.post("/v1/inventory/adjustments", headers=manager, json={
            "branch_id": 2,
            "item_name": "کاغذ A4",
            "unit": "بسته",
            "movement_type": "in",
            "quantity": 1,
            "unit_cost_toman": 100000,
            "description": "تست مرز دسترسی شعب",
        })
        assert denied_write.status_code == 403, denied_write.text

        # A regular employee assigned to branch 1 cannot use warehouse APIs.
        staff_created = client.post("/v1/auth/users", headers=owner, json={
            "username": "scope.staff",
            "password": "Scope-staff-password-123!",
            "role": "staff",
            "branch_ids": [1],
        })
        assert staff_created.status_code == 201, staff_created.text
        staff = _login(client, "scope.staff", "Scope-staff-password-123!")
        denied_role = client.get("/v1/inventory", headers=staff, params={"branch_id": 1})
        assert denied_role.status_code == 403, denied_role.text
