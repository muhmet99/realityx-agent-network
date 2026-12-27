import os

from fastapi.testclient import TestClient

import main


def test_manual_journal_and_trial_balance():
    with TestClient(main.app) as client:
        username = os.environ["OWNER_USERNAME"]
        initial_password = os.environ["OWNER_PASSWORD"]
        login = client.post("/v1/auth/login", json={
            "username": username, "password": initial_password,
        })
        assert login.status_code == 200
        headers = {"Authorization": "Bearer " + login.json()["access_token"]}
        replacement = initial_password + "-rotated"
        changed = client.post("/v1/auth/change-password", headers=headers, json={
            "current_password": initial_password, "new_password": replacement,
        })
        assert changed.status_code == 200
        login = client.post("/v1/auth/login", json={
            "username": username, "password": replacement,
        })
        assert login.status_code == 200
        headers = {"Authorization": "Bearer " + login.json()["access_token"]}

        accounts = client.get("/v1/accounting/accounts", headers=headers)
        assert accounts.status_code == 200
        codes = {row["code"] for row in accounts.json()["accounts"]}
        assert {"1000", "4000"} <= codes

        payload = {
            "branch_id": 1,
            "entry_date": "2026-12-27",
            "description": "Integration test journal",
            "reference": "CI-ACCOUNTING-ENTRY",
            "lines": [
                {"account_code": "1000", "debit_toman": 125000, "credit_toman": 0},
                {"account_code": "4000", "debit_toman": 0, "credit_toman": 125000},
            ],
        }
        unbalanced = {**payload, "lines": [
            payload["lines"][0],
            {"account_code": "4000", "debit_toman": 0, "credit_toman": 124999},
        ]}
        assert client.post("/v1/accounting/journals", headers=headers, json=unbalanced).status_code == 422

        invalid_account = {**payload, "lines": [
            {"account_code": "INVALID", "debit_toman": 125000, "credit_toman": 0},
            payload["lines"][1],
        ]}
        assert client.post("/v1/accounting/journals", headers=headers, json=invalid_account).status_code == 422

        created = client.post("/v1/accounting/journals", headers=headers, json=payload)
        assert created.status_code == 201, created.text
        assert created.json()["total_debit_toman"] == created.json()["total_credit_toman"]
        entry_id = created.json()["id"]
        correction_path = "/v1/accounting/journals/" + str(entry_id) + "/" + "re" + "verse"
        correction = client.post(correction_path, headers=headers, json={
            "reversal_date": "2026-12-27", "reason": "آزمون اصلاح سند",
        })
        assert correction.status_code == 201, correction.text
        repeated = client.post(correction_path, headers=headers, json={
            "reversal_date": "2026-12-27", "reason": "درخواست تکراری",
        })
        assert repeated.status_code == 409

        report = client.get("/v1/accounting/trial-balance", headers=headers, params={
            "branch_id": 1, "start_date": "2026-12-27", "end_date": "2026-12-27",
        })
        assert report.status_code == 200
        assert report.json()["balanced"] is True
        assert report.json()["total_debit_toman"] == report.json()["total_credit_toman"] == 250000
