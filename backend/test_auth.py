from fastapi.testclient import TestClient

import main


def test_first_login_password_rotation_and_owner_session_controls(monkeypatch):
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

        cash_session = client.post("/v1/cash-sessions/open", headers=owner_headers, json={
            "branch_id": 1, "opening_balance_toman": 0,
        })
        assert cash_session.status_code == 201, cash_session.text

        sale = client.post("/v1/sales", headers=owner_headers, json={
            "branch_id": 1, "amount_toman": 125000, "payment_method": "cash",
        })
        assert sale.status_code == 201
        expense = client.post("/v1/expenses", headers=owner_headers, json={
            "branch_id": 1, "amount_toman": 25000, "payment_method": "cash",
            "category": "supplies",
        })
        assert expense.status_code == 201

        card_sale = client.post("/v1/sales", headers=owner_headers, json={
            "branch_id": 1, "amount_toman": 75000, "payment_method": "card",
        })
        assert card_sale.status_code == 201
        card_expense = client.post("/v1/expenses", headers=owner_headers, json={
            "branch_id": 1, "amount_toman": 10000, "payment_method": "card",
            "category": "fees",
        })
        assert card_expense.status_code == 201
        deposit = client.post("/v1/cash-movements", headers=owner_headers, json={
            "branch_id": 1, "movement_type": "deposit", "amount_toman": 50000,
        })
        assert deposit.status_code == 201
        withdrawal = client.post("/v1/cash-movements", headers=owner_headers, json={
            "branch_id": 1, "movement_type": "withdrawal", "amount_toman": 10000,
        })
        assert withdrawal.status_code == 201
        closed_cash = client.post("/v1/cash-sessions/" + str(cash_session.json()["id"]) + "/close",
            headers=owner_headers, json={"counted_balance_toman": 140000})
        assert closed_cash.status_code == 200
        assert client.post("/v1/sales", headers=owner_headers, json={
            "branch_id": 1, "amount_toman": 1000, "payment_method": "cash",
        }).status_code == 409
        assert client.post("/v1/cash-movements", headers=owner_headers, json={
            "branch_id": 1, "movement_type": "deposit", "amount_toman": 1000,
        }).status_code == 409
        reopened_with_shortage = client.post("/v1/cash-sessions/open", headers=owner_headers, json={
            "branch_id": 1, "opening_balance_toman": 135000,
        })
        assert reopened_with_shortage.status_code == 201
        assert reopened_with_shortage.json()["opening_adjustment_toman"] == -5000
        assert reopened_with_shortage.json()["opening_adjustment_type"] == "shortage"
        from datetime import datetime
        from zoneinfo import ZoneInfo
        business_day = datetime.now(ZoneInfo("Asia/Tehran")).date().isoformat()
        report = client.get("/v1/reports/profit-loss", headers=owner_headers,
                            params={"start_date": business_day, "end_date": business_day})
        assert report.status_code == 200
        assert report.json()["sales_toman"] >= 125000
        assert report.json()["expenses_toman"] >= 25000
        assert report.json()["cash_sales_toman"] >= 125000
        assert report.json()["card_sales_toman"] >= 75000
        assert report.json()["cash_expenses_toman"] >= 25000
        assert report.json()["card_expenses_toman"] >= 10000
        assert report.json()["deposits_toman"] >= 50000
        assert report.json()["withdrawals_toman"] >= 10000
        assert report.json()["cash_net_movement_toman"] >= 140000
        branch_report = report.json()["branches"][0]
        assert branch_report["branch_name"]
        assert branch_report["cash_net_movement_toman"] >= 140000

        # Voice/chat financial answers must use live authorized DB totals.
        captured = {}
        class FakeResponse:
            def raise_for_status(self):
                return None
            def json(self):
                return {"choices": [{"message": {"content": "گزارش مالی امروز آماده است."}}]}
        class FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False
            async def post(self, url, json, headers):
                captured["body"] = json
                return FakeResponse()
        monkeypatch.setenv("LLM_API_KEY", "ci-test-key")
        monkeypatch.setattr(main.httpx, "AsyncClient", FakeAsyncClient)
        voice_report = client.post("/v1/chat", headers=owner_headers, json={
            "message": "گزارش فروش و هزینه و صندوق امروز شعبه ۱",
            "agent_id": "general",
            "language": "fa",
        })
        assert voice_report.status_code == 200
        assert voice_report.json()["reply"] == "گزارش مالی امروز آماده است."
        prompt = captured["body"]["messages"][0]["content"]
        assert '"فروش_امروز_تومان": 200000' in prompt
        assert '"فروش_نقدی_تومان": 125000' in prompt
        assert '"فروش_کارتخوان_تومان": 75000' in prompt
        assert '"هزینه_امروز_تومان": 35000' in prompt
        assert '"واریز_صندوق_تومان": 50000' in prompt
        assert '"برداشت_صندوق_تومان": 10000' in prompt
        assert "شعبه" in prompt

        # Staff must not access financial context through voice/chat.
        denied_voice_report = client.post("/v1/chat", headers=staff_headers, json={
            "message": "فروش امروز",
            "agent_id": "general",
            "language": "fa",
        })
        assert denied_voice_report.status_code == 403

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


def test_login_is_temporarily_locked_after_five_failed_attempts():
    import uuid

    username = "lockout-" + uuid.uuid4().hex[:12]
    with TestClient(main.app) as client:
        for attempt in range(5):
            response = client.post("/v1/auth/login", json={
                "username": username,
                "password": "Definitely-wrong-password-123!",
            })
            assert response.status_code == (429 if attempt == 4 else 401)
        blocked = client.post("/v1/auth/login", json={
            "username": username,
            "password": "Any-password-123!",
        })
        assert blocked.status_code == 429
        assert "قفل" in blocked.json()["detail"]



def test_staff_cannot_read_inventory_or_manager_attendance_and_is_branch_scoped():
    import uuid
    from auth import Branch, SessionLocal, User, hash_password

    suffix = uuid.uuid4().hex[:10]
    owner_name = f"test-owner-{suffix}"
    staff_name = f"test-staff-{suffix}"
    with TestClient(main.app) as client:
        with SessionLocal() as db:
            owner = User(username=owner_name, password_hash=hash_password("Owner-test-password-123!"),
                         role="owner", is_active=True, must_change_password=False)
            db.add(owner)
            db.commit()

        owner_login = client.post("/v1/auth/login", json={
            "username": owner_name, "password": "Owner-test-password-123!"
        })
        assert owner_login.status_code == 200
        owner_headers = {"Authorization": f"Bearer {owner_login.json()['access_token']}"}

        created = client.post("/v1/auth/users", headers=owner_headers, json={
            "username": staff_name, "password": "Staff-test-password-123!",
            "role": "staff", "branch_ids": [1]
        })
        assert created.status_code == 201

        first_login = client.post("/v1/auth/login", json={
            "username": staff_name, "password": "Staff-test-password-123!"
        })
        assert first_login.status_code == 200
        first_headers = {"Authorization": f"Bearer {first_login.json()['access_token']}"}
        changed = client.post("/v1/auth/change-password", headers=first_headers, json={
            "current_password": "Staff-test-password-123!",
            "new_password": "Staff-final-password-456!"
        })
        assert changed.status_code == 200

        staff_login = client.post("/v1/auth/login", json={
            "username": staff_name, "password": "Staff-final-password-456!"
        })
        assert staff_login.status_code == 200
        staff_headers = {"Authorization": f"Bearer {staff_login.json()['access_token']}"}

        assert client.get("/v1/branches", headers=staff_headers).json()["branches"] == [
            {"id": 1, "name": "شعبه 1"}
        ]
        assert client.get("/v1/inventory?branch_id=1", headers=staff_headers).status_code == 403
        assert client.get("/v1/inventory/alerts?branch_id=1", headers=staff_headers).status_code == 403
        assert client.get("/v1/inventory/valuation?branch_id=1", headers=staff_headers).status_code == 403
        assert client.get("/v1/attendance/summary", headers=staff_headers).status_code == 403
        assert client.get("/v1/attendance/staff?branch_id=1", headers=staff_headers).status_code == 403
        assert client.get("/v1/payroll?branch_id=1", headers=staff_headers).status_code == 403
        assert client.get("/v1/auth/users", headers=staff_headers).status_code == 403
        assert client.get("/v1/attendance/me?branch_id=2", headers=staff_headers).status_code == 403
