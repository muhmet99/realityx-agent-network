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
        assert "/v1/announcements/{announcement_id}/ack" in paths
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
