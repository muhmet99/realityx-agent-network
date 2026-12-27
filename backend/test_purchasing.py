from fastapi.testclient import TestClient
import main


def owner_headers(client):
    login = client.post("/v1/auth/login", json={
        "username": "ci-owner", "password": "CI-owner-initial-password-123!"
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
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_purchase_receipt_updates_inventory_once_and_records_history():
    with TestClient(main.app) as client:
        headers = owner_headers(client)
        supplier = client.post("/v1/suppliers", headers=headers, json={
            "name": "تأمین‌کننده آزمایشی", "phone": "000"
        })
        assert supplier.status_code == 201
        purchase = client.post("/v1/purchases", headers=headers, json={
            "branch_id": 1, "supplier_id": supplier.json()["id"],
            "notes": "تست دریافت",
            "due_date": "2027-01-15", "due_note": "تسویه پایان ماه",
            "lines": [
                {"item_name": "کاغذ A4", "unit": "بسته", "quantity": 12,
                 "unit_cost_toman": 85000},
                {"item_name": "تونر", "unit": "عدد", "quantity": 2,
                 "unit_cost_toman": 450000}
            ]
        })
        assert purchase.status_code == 201
        assert purchase.json()["total_toman"] == 1_920_000
        purchase_id = purchase.json()["id"]
        listed = client.get("/v1/purchases", headers=headers, params={"branch_id": 1})
        due = next(row for row in listed.json()["purchases"] if row["id"] == purchase_id)
        assert due["due_date"] == "2027-01-15"
        due_alerts = client.get("/v1/purchases/due", headers=headers, params={"branch_id": 1})
        assert due_alerts.status_code == 200

        received = client.post(f"/v1/purchases/{purchase_id}/receive", headers=headers)
        assert received.status_code == 200
        assert received.json()["status"] == "received"
        duplicate = client.post(f"/v1/purchases/{purchase_id}/receive", headers=headers)
        assert duplicate.status_code == 409

        stock = client.get("/v1/inventory", headers=headers, params={"branch_id": 1})
        assert stock.status_code == 200
        quantities = {x["name"]: x["quantity"] for x in stock.json()["items"]}
        assert quantities["کاغذ A4"] == 12
        assert quantities["تونر"] == 2

        movements = client.get("/v1/inventory/movements", headers=headers,
                               params={"branch_id": 1})
        assert movements.status_code == 200
        assert len(movements.json()["movements"]) == 2
