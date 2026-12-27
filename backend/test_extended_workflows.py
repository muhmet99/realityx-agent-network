from datetime import date, datetime
from zoneinfo import ZoneInfo
from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook

import main


def test_financial_export_cash_reconciliation_repairs_and_attendance():
    with TestClient(main.app) as client:
        login = client.post("/v1/auth/login", json={
            "username": "ci-owner",
            "password": "CI-owner-initial-password-123!",
        })
        assert login.status_code == 200
        first_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        changed = client.post("/v1/auth/change-password", headers=first_headers, json={
            "current_password": "CI-owner-initial-password-123!",
            "new_password": "CI-owner-final-password-456!",
        })
        assert changed.status_code == 200
        login = client.post("/v1/auth/login", json={
            "username": "ci-owner",
            "password": "CI-owner-final-password-456!",
        })
        assert login.status_code == 200
        owner_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        opened = client.post("/v1/cash-sessions/open", headers=owner_headers, json={
            "branch_id": 1, "opening_balance_toman": 500000,
        })
        assert opened.status_code == 201
        session_id = opened.json()["id"]
        assert client.post("/v1/cash-sessions/open", headers=owner_headers, json={
            "branch_id": 1, "opening_balance_toman": 0,
        }).status_code == 409

        assert client.post("/v1/sales", headers=owner_headers, json={
            "branch_id": 1, "amount_toman": 100000, "payment_method": "cash",
            "description": "فروش نقدی آزمون",
        }).status_code == 201
        assert client.post("/v1/sales", headers=owner_headers, json={
            "branch_id": 1, "amount_toman": 75000, "payment_method": "card",
            "description": "فروش کارت آزمون",
        }).status_code == 201

        preview = client.post("/v1/assistant/commands/preview", headers=owner_headers, json={
            "branch_id": 1, "command_text": "فروش ۲۵۰ هزار تومان نقدی شعبه ۱",
        })
        assert preview.status_code == 201
        assert preview.json()["amount_toman"] == 250000
        command_id = preview.json()["id"]
        executed = client.post(f"/v1/assistant/commands/{command_id}/confirm", headers=owner_headers)
        assert executed.status_code == 200
        assert executed.json()["status"] == "executed"
        assert client.post(f"/v1/assistant/commands/{command_id}/confirm", headers=owner_headers).status_code == 409
        assert client.post("/v1/expenses", headers=owner_headers, json={
            "branch_id": 1, "amount_toman": 25000, "payment_method": "cash",
            "category": "supplies", "description": "هزینه نقدی آزمون",
        }).status_code == 201
        assert client.post("/v1/cash-movements", headers=owner_headers, json={
            "branch_id": 1, "movement_type": "deposit", "amount_toman": 50000,
            "description": "واریز آزمون",
        }).status_code == 201
        assert client.post("/v1/cash-movements", headers=owner_headers, json={
            "branch_id": 1, "movement_type": "withdrawal", "amount_toman": 10000,
            "description": "برداشت آزمون",
        }).status_code == 201

        closed = client.post(f"/v1/cash-sessions/{session_id}/close", headers=owner_headers,
                             json={"counted_balance_toman": 865000})
        assert closed.status_code == 200
        assert closed.json()["expected_balance_toman"] == 865000
        assert closed.json()["discrepancy_toman"] == 0
        assert client.post(f"/v1/cash-sessions/{session_id}/close", headers=owner_headers,
                           json={"counted_balance_toman": 865000}).status_code == 409

        report_params = {"start_date": datetime.now(ZoneInfo('Asia/Tehran')).date().isoformat(),
                         "end_date": datetime.now(ZoneInfo('Asia/Tehran')).date().isoformat(), "branch_id": 1}
        report = client.get("/v1/reports/profit-loss", headers=owner_headers,
                            params=report_params)
        assert report.status_code == 200
        assert report.json()["cash_sales_toman"] >= 100000
        assert report.json()["card_sales_toman"] >= 75000
        assert report.json()["cash_net_movement_toman"] >= 115000

        excel = client.get("/v1/reports/profit-loss.xlsx", headers=owner_headers,
                           params=report_params)
        assert excel.status_code == 200
        assert "spreadsheetml.sheet" in excel.headers["content-type"]
        workbook = load_workbook(BytesIO(excel.content), read_only=True, data_only=True)
        assert workbook.sheetnames == ["گزارش مالی", "ریز تراکنش‌ها"]
        ledger = list(workbook["ریز تراکنش‌ها"].iter_rows(values_only=True))
        assert any(row[2] == "فروش" and row[4] == 100000 for row in ledger)
        assert any(row[2] == "واریز صندوق" and row[4] == 50000 for row in ledger)
        assert any(row[2] == "برداشت صندوق" and row[4] == 10000 for row in ledger)
        workbook.close()

        device = client.post("/v1/devices", headers=owner_headers, json={
            "branch_id": 1, "name": "دستگاه کپی آزمون",
            "model": "QA-100", "serial_number": "CI-QA-100",
        })
        assert device.status_code == 201
        device_id = device.json()["id"]
        repair = client.post(f"/v1/devices/{device_id}/repairs", headers=owner_headers,
                             json={"description": "کیفیت چاپ کاهش یافته است"})
        assert repair.status_code == 201
        repair_id = repair.json()["id"]
        devices = client.get("/v1/devices", headers=owner_headers,
                             params={"branch_id": 1})
        assert any(item["id"] == device_id and item["status"] == "maintenance"
                   for item in devices.json()["devices"])
        completed = client.patch(f"/v1/repairs/{repair_id}", headers=owner_headers, json={
            "status": "completed", "cost_toman": 180000,
            "technician_notes": "سرویس کامل انجام شد",
        })
        assert completed.status_code == 200
        assert completed.json()["cost_toman"] == 180000
        assert client.patch(f"/v1/repairs/{repair_id}", headers=owner_headers, json={
            "status": "in_progress", "cost_toman": 0,
        }).status_code == 409

        geofence = client.put("/v1/attendance/geofence", headers=owner_headers, json={
            "branch_id": 1, "latitude": 35.6892, "longitude": 51.3890,
            "radius_m": 150, "enabled": True,
        })
        assert geofence.status_code == 200
        staff = client.post("/v1/auth/users", headers=owner_headers, json={
            "username": "ci-attendance-staff",
            "password": "Attendance-initial-password-123!",
            "role": "staff", "branch_ids": [1],
        })
        assert staff.status_code == 201
        staff_login = client.post("/v1/auth/login", json={
            "username": "ci-attendance-staff",
            "password": "Attendance-initial-password-123!",
        })
        assert staff_login.status_code == 200
        staff_first_headers = {"Authorization": f"Bearer {staff_login.json()['access_token']}"}
        assert client.post("/v1/auth/change-password", headers=staff_first_headers, json={
            "current_password": "Attendance-initial-password-123!",
            "new_password": "Attendance-final-password-456!",
        }).status_code == 200
        staff_login = client.post("/v1/auth/login", json={
            "username": "ci-attendance-staff",
            "password": "Attendance-final-password-456!",
        })
        staff_headers = {"Authorization": f"Bearer {staff_login.json()['access_token']}"}
        assert client.post('/v1/assistant/commands/preview', headers=staff_headers, json={'branch_id': 1, 'command_text': 'فروش ۲۵۰ هزار تومان نقدی شعبه ۱'}).status_code == 403
        assert client.post("/v1/sales", headers=staff_headers, json={
            "branch_id": 1, "amount_toman": 1, "payment_method": "cash",
            "description": "staff direct-sale bypass must be denied",
        }).status_code == 403

        tariff = client.post("/v1/services", headers=owner_headers, json={
            "branch_id": 1, "title": "چاپ سیاه و سفید", "unit": "برگ",
            "price_toman": 2000,
        })
        assert tariff.status_code == 201
        service_id = tariff.json()["id"]
        assert client.post("/v1/orders", headers=staff_headers, json={
            "branch_id": 1, "lines": [{"title": "قیمت‌گذاری دستی", "quantity": 1,
                                        "unit_price_toman": 1}],
        }).status_code == 403
        assert client.post("/v1/orders", headers=staff_headers, json={
            "branch_id": 1, "lines": [{"service_id": service_id, "quantity": 2,
                                        "unit_price_toman": 1}],
        }).status_code == 403
        staff_order = client.post("/v1/orders", headers=staff_headers, json={
            "branch_id": 1, "lines": [{"service_id": service_id, "quantity": 2}],
        })
        assert staff_order.status_code == 201
        assert staff_order.json()["total_toman"] == 4000
        assert client.put("/v1/orders/" + str(staff_order.json()["id"]), headers=staff_headers, json={
            "lines": [{"service_id": service_id, "quantity": 2, "unit_price_toman": 0}],
            "description": "تلاش برای تغییر تعرفه",
        }).status_code == 403
        assert client.put("/v1/orders/" + str(staff_order.json()["id"]), headers=staff_headers, json={
            "lines": [{"service_id": service_id, "quantity": 3}],
            "description": "تغییر تعداد مجاز",
        }).status_code == 200
        tariff_update = client.put("/v1/services/" + str(service_id), headers=owner_headers, json={
            "title": "چاپ سیاه و سفید", "unit": "برگ", "price_toman": 2500,
            "is_active": True,
        })
        assert tariff_update.status_code == 200
        order_snapshot = client.get("/v1/orders/" + str(staff_order.json()["id"]), headers=staff_headers)
        assert order_snapshot.json()["total_toman"] == 6000
        assert order_snapshot.json()["lines"][0]["unit_price_toman"] == 2000
        deactivated_tariff = client.put("/v1/services/" + str(service_id), headers=owner_headers, json={
            "title": "چاپ سیاه و سفید", "unit": "برگ", "price_toman": 2500,
            "is_active": False,
        })
        assert deactivated_tariff.status_code == 200
        assert client.post("/v1/orders", headers=staff_headers, json={
            "branch_id": 1, "lines": [{"service_id": service_id, "quantity": 1}],
        }).status_code == 404
        completed_staff_order = client.patch("/v1/orders/" + str(staff_order.json()["id"]),
            headers=staff_headers, json={"status": "completed", "payment_method": "card"})
        assert completed_staff_order.status_code == 200
        assert completed_staff_order.json()["status"] == "completed"
        assert completed_staff_order.json()["sale_id"] is not None
        assert client.patch("/v1/orders/" + str(staff_order.json()["id"]),
            headers=staff_headers, json={"status": "completed", "payment_method": "card"}).status_code == 409

        event = {"branch_id": 1, "latitude": 35.6892, "longitude": 51.3890,
                 "accuracy_m": 10}
        check_in = client.post("/v1/attendance/events", headers=staff_headers,
                               json={**event, "event_type": "check_in"})
        assert check_in.status_code == 201
        assert client.post("/v1/attendance/events", headers=staff_headers,
                           json={**event, "event_type": "check_in"}).status_code == 409
        outside = {**event, "event_type": "check_out", "latitude": 35.7000}
        assert client.post("/v1/attendance/events", headers=staff_headers,
                           json=outside).status_code == 403
        check_out = client.post("/v1/attendance/events", headers=staff_headers,
                                json={**event, "event_type": "check_out"})
        assert check_out.status_code == 201
        history = client.get("/v1/attendance/me", headers=staff_headers,
                             params={"branch_id": 1})
        assert history.status_code == 200
        assert len(history.json()["events"]) == 2
