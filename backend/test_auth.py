from fastapi.testclient import TestClient

import main


def test_first_login_password_rotation_and_owner_session_controls():
    with TestClient(main.app) as client:
        login = client.post("/v1/auth/login", json={
            "username": "ci-owner",
            "password": "CI-owner-initial-password-123!",
        })
        assert login.status_code == 200
        first_token = login.json()["access_token"]
        first_headers = {"Authorization": f"Bearer {first_token}"}
        assert login.json()["must_change_password"] is True

        # A first-login token cannot call protected business APIs.
        blocked = client.get("/v1/agents", headers=first_headers)
        assert blocked.status_code == 403

        changed = client.post("/v1/auth/change-password", headers=first_headers, json={
            "current_password": "CI-owner-initial-password-123!",
            "new_password": "CI-owner-final-password-456!",
        })
        assert changed.status_code == 200

        # Password changes revoke all prior sessions.
        assert client.get("/v1/auth/me", headers=first_headers).status_code == 401

        owner_login = client.post("/v1/auth/login", json={
            "username": "ci-owner",
            "password": "CI-owner-final-password-456!",
        })
        assert owner_login.status_code == 200
        owner_headers = {"Authorization": f"Bearer {owner_login.json()['access_token']}"}

        created = client.post("/v1/auth/users", headers=owner_headers, json={
            "username": "branch.staff",
            "password": "Staff-initial-password-123!",
            "role": "staff",
            "branch_ids": [1],
        })
        assert created.status_code == 201
        staff_id = created.json()["id"]

        staff_login = client.post("/v1/auth/login", json={
            "username": "branch.staff",
            "password": "Staff-initial-password-123!",
        })
        assert staff_login.status_code == 200
        staff_headers = {"Authorization": f"Bearer {staff_login.json()['access_token']}"}
        assert client.get("/v1/agents", headers=staff_headers).status_code == 403

        sale = client.post("/v1/sales", headers=owner_headers, json={
            "branch_id": 1, "amount_toman": 125000, "payment_method": "cash",
        })
        assert sale.status_code == 201
        expense = client.post("/v1/expenses", headers=owner_headers, json={
            "branch_id": 1, "amount_toman": 25000, "payment_method": "cash",
            "category": "supplies",
        })
        assert expense.status_code == 201
        from datetime import date
        report = client.get("/v1/reports/profit-loss", headers=owner_headers,
                            params={"start_date": date.today().isoformat(),
                                    "end_date": date.today().isoformat()})
        assert report.status_code == 200
        assert report.json()["sales_toman"] >= 125000
        assert report.json()["expenses_toman"] >= 25000

        # Owner password reset must revoke the employee's existing session.
        reset = client.post(f"/v1/auth/users/{staff_id}/reset-password",
                            headers=owner_headers,
                            json={"new_password": "Staff-reset-password-789!"})
        assert reset.status_code == 200
        assert client.get("/v1/auth/me", headers=staff_headers).status_code == 401

        users = client.get("/v1/auth/users", headers=owner_headers)
        assert users.status_code == 200
        assert any(u["id"] == staff_id and u["branch_ids"] == [1] for u in users.json()["users"])

        deactivated = client.patch(f"/v1/auth/users/{staff_id}/deactivate", headers=owner_headers)
        assert deactivated.status_code == 200
        assert client.post("/v1/auth/login", json={
            "username": "branch.staff",
            "password": "Staff-reset-password-789!",
        }).status_code == 403
