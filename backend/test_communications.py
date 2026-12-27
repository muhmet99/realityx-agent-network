from fastapi.testclient import TestClient
import main


def test_communications_routes_are_registered():
    with TestClient(main.app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        paths = response.json()["paths"]
        assert "/v1/internal/messages" in paths
        assert "/v1/internal/messages/{message_id}/reply" in paths
        assert "/v1/announcements" in paths
        assert "/v1/announcements/direct" in paths
        assert "/v1/manager-contact" in paths
        assert "/v1/reports/profit-loss.xlsx" in paths
        assert "/v1/announcements/{announcement_id}/ack" in paths
        assert "/v1/announcements/{announcement_id}/status" in paths
        assert "/v1/notifications" in paths
        assert "/v1/notifications/{notification_id}/read" in paths


def test_bulk_announcement_is_atomic_and_branch_scoped():
    with TestClient(main.app) as client:
        first = client.post("/v1/auth/login", json={
            "username": "ci-owner", "password": "CI-owner-initial-password-123!"
        })
        assert first.status_code == 200
        first_headers = {"Authorization": f"Bearer {first.json()['access_token']}"}
        changed = client.post("/v1/auth/change-password", headers=first_headers, json={
            "current_password": "CI-owner-initial-password-123!",
            "new_password": "CI-owner-final-password-456!",
        })
        assert changed.status_code == 200
        login = client.post("/v1/auth/login", json={
            "username": "ci-owner", "password": "CI-owner-final-password-456!"
        })
        owner_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        contact = client.put("/v1/manager-contact", headers=owner_headers, json={
            "phone_number": "+989121234567",
        })
        assert contact.status_code == 200
        assert contact.json()["phone_number"] == "+989121234567"

        created = client.post("/v1/announcements/bulk", headers=owner_headers, json={
            "branch_ids": [1, 3, 5], "title": "اطلاعیه آزمون", "body": "متن اطلاعیه",
        })
        assert created.status_code == 201
        assert created.json()["created_count"] == 3
        assert [x["branch_id"] for x in created.json()["announcements"]] == [1, 3, 5]

        invalid = client.post("/v1/announcements/bulk", headers=owner_headers, json={
            "branch_ids": [1, 1], "title": "تکراری", "body": "نباید ثبت شود",
        })
        assert invalid.status_code == 422
        all_branches = client.post("/v1/announcements/bulk", headers=owner_headers, json={
            "branch_ids": list(range(1, 10)), "title": "همگانی", "body": "برای نه شعبه",
        })
        assert all_branches.status_code == 201
        assert all_branches.json()["created_count"] == 9

        # The financial workbook is generated server-side and remains owner-scoped.
        workbook = client.get(
            "/v1/reports/profit-loss.xlsx?start_date=2026-12-01&end_date=2026-12-26",
            headers=owner_headers,
        )
        assert workbook.status_code == 200
        assert workbook.headers["content-type"].startswith(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        assert workbook.content[:2] == b"PK"

        created_user = client.post("/v1/auth/users", headers=owner_headers, json={
            "username": "ci-branch-staff", "password": "Staff-initial-password-123!",
            "role": "staff", "branch_ids": [1],
        })
        assert created_user.status_code == 201
        staff_id = created_user.json()["id"]
        direct = client.post("/v1/announcements/direct", headers=owner_headers, json={
            "user_id": staff_id, "title": "پیام خصوصی", "body": "فقط برای همین کارمند",
        })
        assert direct.status_code == 201
        direct_id = direct.json()["id"]

        staff_login = client.post("/v1/auth/login", json={
            "username": "ci-branch-staff", "password": "Staff-initial-password-123!",
        })
        assert staff_login.status_code == 200
        staff_headers = {"Authorization": f"Bearer {staff_login.json()['access_token']}"}
        changed_staff = client.post("/v1/auth/change-password", headers=staff_headers, json={
            "current_password": "Staff-initial-password-123!",
            "new_password": "Staff-final-password-456!",
        })
        assert changed_staff.status_code == 200
        staff_login = client.post("/v1/auth/login", json={
            "username": "ci-branch-staff", "password": "Staff-final-password-456!",
        })
        staff_headers = {"Authorization": f"Bearer {staff_login.json()['access_token']}"}
        staff_contact = client.get("/v1/manager-contact", headers=staff_headers)
        assert staff_contact.status_code == 200
        assert staff_contact.json()["phone_number"] == "+989121234567"
        visible = client.get("/v1/announcements", headers=staff_headers)
        assert any(item["id"] == direct_id and item["direct"] for item in visible.json()["announcements"])

        sent = client.post("/v1/internal/messages", headers=staff_headers, json={
            "subject": "گزارش خرابی دستگاه", "body": "دستگاه شعبه نیاز به بررسی دارد",
        })
        assert sent.status_code == 201
        staff_messages = client.get("/v1/internal/messages", headers=staff_headers)
        assert staff_messages.status_code == 200
        assert staff_messages.json()["messages"][0]["branch_id"] == 1
        assert staff_messages.json()["messages"][0]["branch_name"]

        # A retry with the same key must replay the original result, not create
        # a second staff message or a second owner notification.
        import uuid
        key = str(uuid.uuid4())
        retry_headers = {**staff_headers, "Idempotency-Key": key}
        retry_payload = {"subject": "گزارش با کلید یکتا", "body": "ثبت فقط یک بار"}
        first = client.post("/v1/internal/messages", headers=retry_headers, json=retry_payload)
        second = client.post("/v1/internal/messages", headers=retry_headers, json=retry_payload)
        assert first.status_code == second.status_code == 201
        assert first.json() == second.json()
        conflict = client.post("/v1/internal/messages", headers=retry_headers, json={
            "subject": "متن متفاوت", "body": "استفاده مجدد از کلید ممنوع",
        })
        assert conflict.status_code == 409
        refreshed = client.get("/v1/internal/messages", headers=staff_headers)
        matching = [m for m in refreshed.json()["messages"] if m["subject"] == retry_payload["subject"]]
        assert len(matching) == 1
