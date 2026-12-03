"""FastAPI smoke tests. Uses in-memory DB; no network for these paths."""

from fastapi.testclient import TestClient

from backend.main import app


def test_health_and_status_shape(tmp_path, monkeypatch):
    monkeypatch.setenv("QUANT12_DB_PATH", str(tmp_path / "api.db"))
    monkeypatch.setenv("QUANT12_CYCLE_INTERVAL_S", "999")
    with TestClient(app) as client:
        r = client.get("/health")
        assert r.status_code == 200 and r.json()["mode"] == "PAPER" and r.json()["real_orders"] is False

        s = client.get("/api/status")
        assert s.status_code == 200
        body = s.json()
        assert body["mode"] == "PAPER"
        assert body["real_orders"] is False
        assert body["capital_inicial_cop"] in ("50000.00", "50000")
        assert len(body["agents_detail"]) == 12
        ids = [a["id"] for a in body["agents_detail"]]
        assert ids == [f"AG-{i:02d}" for i in range(1, 13)]
        # backward compatible keys from original API
        for k in ("mode", "capital_cop", "agents", "error", "quote", "running"):
            assert k in body

        # admin endpoints on loopback work without token; emergency stop toggles kill switch
        r = client.post("/api/emergency-stop")
        assert r.status_code == 200 and r.json()["kill_switch"] is True
        s2 = client.get("/api/status").json()
        assert s2["kill_switch"] is True
        r = client.post("/api/emergency-resume")
        assert r.status_code == 200 and r.json()["kill_switch"] is False

        # agents endpoints
        assert client.get("/api/agents").status_code == 200
        assert client.get("/api/agents/AG-09").json()["name"] == "Risk Manager"
        assert client.get("/api/agents/AG-99").status_code == 404

        # events / orders / trades / performance endpoints exist
        assert client.get("/api/events").status_code == 200
        assert client.get("/api/orders").status_code == 200
        assert client.get("/api/trades").status_code == 200
        assert client.get("/api/ledger").status_code == 200
        perf = client.get("/api/performance").json()
        assert perf["reproducible"] is True and perf["n_closed_trades"] == 0
        assert client.get("/api/config").json()["paper"] is True


def test_admin_requires_token_when_configured(tmp_path, monkeypatch):
    monkeypatch.setenv("QUANT12_DB_PATH", str(tmp_path / "api2.db"))
    monkeypatch.setenv("QUANT12_ADMIN_TOKEN", "secret-token-123")
    monkeypatch.setenv("QUANT12_CYCLE_INTERVAL_S", "999")
    with TestClient(app) as client:
        assert client.post("/api/emergency-stop").status_code in (401, 403)
        r = client.post("/api/emergency-stop", headers={"X-Admin-Token": "secret-token-123"})
        assert r.status_code == 200
