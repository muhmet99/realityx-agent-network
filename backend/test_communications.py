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
