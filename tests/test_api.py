# PROMPT: Co-create a comprehensive test suite using pytest to validate a FastAPI store intelligence system.
# The tests must verify health status, simulated 503 degradation, event ingestion idempotency, session
# creation, re-entry logic (sessions re-used within 15 minutes, new session created if > 15 minutes),
# POS correlation (marking sessions as converted if visitor entered billing zone in the 5 minutes prior),
# and metrics calculations including conversion rates, funnel stages, heatmap visitor densities, and anomaly alerts.

import pytest
from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app import models

import os

# Use a physical test SQLite database to prevent connection closed issues
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_store.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Override the database dependency in FastAPI app
def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)

@pytest.fixture(autouse=True)
def setup_db():
    # Remove old test db file
    if os.path.exists("./test_store.db"):
        try:
            # Dispose engine connections to unlock the file
            engine.dispose()
            os.remove("./test_store.db")
        except:
            pass
            
    Base.metadata.create_all(bind=engine)
    yield
    
    # Close connections and drop tables
    engine.dispose()
    
    # Clean up test database file
    if os.path.exists("./test_store.db"):
        try:
            os.remove("./test_store.db")
        except:
            pass

def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"

def test_health_degradation():
    # Toggle degraded state
    toggle_resp = client.post("/health/toggle-degrade")
    assert toggle_resp.status_code == 200
    assert toggle_resp.json()["simulated_degradation"] is True

    # Main health check should return 503 during degraded state
    resp = client.get("/health")
    assert resp.status_code == 503

    # Toggle back to normal
    toggle_resp = client.post("/health/toggle-degrade")
    assert toggle_resp.status_code == 200
    assert toggle_resp.json()["simulated_degradation"] is False

    resp = client.get("/health")
    assert resp.status_code == 200

def test_health_stale_feed():
    # 1. Empty DB reports no_events_recorded
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["feed_status"] == "no_events_recorded"

    # 2. Event older than 5 minutes -> stale
    stale_time = datetime.now() - timedelta(minutes=10)
    event_data = {
        "event_id": "evt_stale_check",
        "store_id": "store_A",
        "camera_id": "cam_entry",
        "visitor_id": "visitor_stale",
        "event_type": "ENTRY",
        "timestamp": stale_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "confidence": 0.95
    }
    client.post("/events/ingest", json=event_data)

    resp_stale = client.get("/health")
    assert resp_stale.status_code == 200
    assert resp_stale.json()["feed_status"] == "stale"
    assert resp_stale.json()["feed_latency_seconds"] > 300.0

    # 3. Fresh event -> healthy
    fresh_time = datetime.now() - timedelta(minutes=1)
    event_data_fresh = {
        "event_id": "evt_fresh_check",
        "store_id": "store_A",
        "camera_id": "cam_entry",
        "visitor_id": "visitor_fresh",
        "event_type": "ENTRY",
        "timestamp": fresh_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "confidence": 0.95
    }
    client.post("/events/ingest", json=event_data_fresh)

    resp_fresh = client.get("/health")
    assert resp_fresh.status_code == 200
    assert resp_fresh.json()["feed_status"] == "healthy"
    assert resp_fresh.json()["feed_latency_seconds"] < 300.0

def test_event_ingestion_and_session_creation():
    event_data = {
        "event_id": "evt_001",
        "store_id": "store_A",
        "camera_id": "cam_entry",
        "visitor_id": "visitor_99",
        "event_type": "ENTRY",
        "timestamp": "2026-05-29T10:00:00",
        "confidence": 0.95
    }
    # Ingest event
    resp = client.post("/events/ingest", json=event_data)
    assert resp.status_code == 201
    assert resp.json()["status"] == "success"

    # Verify session was created in DB
    db = TestingSessionLocal()
    session = db.query(models.VisitorSession).filter_by(visitor_id="visitor_99").first()
    assert session is not None
    assert session.store_id == "store_A"
    assert session.entry_time == datetime(2026, 5, 29, 10, 0, 0)
    assert session.exit_time is None
    assert session.is_staff is False
    db.close()

def test_event_ingestion_idempotency():
    event_data = {
        "event_id": "evt_duplicate",
        "store_id": "store_A",
        "camera_id": "cam_entry",
        "visitor_id": "visitor_99",
        "event_type": "ENTRY",
        "timestamp": "2026-05-29T10:00:00",
        "confidence": 0.95
    }
    # Ingest event first time
    resp1 = client.post("/events/ingest", json=event_data)
    assert resp1.status_code == 201

    # Ingest event second time (should be idempotent)
    resp2 = client.post("/events/ingest", json=event_data)
    assert resp2.status_code == 201

    db = TestingSessionLocal()
    events_count = db.query(models.Event).filter_by(event_id="evt_duplicate").count()
    assert events_count == 1
    db.close()

def test_reentry_logic_within_window():
    # 1. First entry
    client.post("/events/ingest", json={
        "event_id": "evt_re_1",
        "store_id": "store_A",
        "camera_id": "cam_entry",
        "visitor_id": "visitor_re",
        "event_type": "ENTRY",
        "timestamp": "2026-05-29T10:00:00",
        "confidence": 0.95
    })
    # 2. Exit at 10:10
    client.post("/events/ingest", json={
        "event_id": "evt_re_2",
        "store_id": "store_A",
        "camera_id": "cam_exit",
        "visitor_id": "visitor_re",
        "event_type": "EXIT",
        "timestamp": "2026-05-29T10:10:00",
        "confidence": 0.95
    })
    
    db = TestingSessionLocal()
    session = db.query(models.VisitorSession).filter_by(visitor_id="visitor_re").first()
    assert session.exit_time == datetime(2026, 5, 29, 10, 10, 0)
    db.close()

    # 3. Re-entry at 10:20 (10 minutes later, within 15-minute window)
    client.post("/events/ingest", json={
        "event_id": "evt_re_3",
        "store_id": "store_A",
        "camera_id": "cam_entry",
        "visitor_id": "visitor_re",
        "event_type": "ENTRY",
        "timestamp": "2026-05-29T10:20:00",
        "confidence": 0.95
    })

    db = TestingSessionLocal()
    sessions = db.query(models.VisitorSession).filter_by(visitor_id="visitor_re").all()
    # Should reuse the same session, not create a new one
    assert len(sessions) == 1
    assert sessions[0].exit_time is None
    db.close()

def test_reentry_logic_outside_window():
    # 1. Entry
    client.post("/events/ingest", json={
        "event_id": "evt_out_1",
        "store_id": "store_A",
        "camera_id": "cam_entry",
        "visitor_id": "visitor_out",
        "event_type": "ENTRY",
        "timestamp": "2026-05-29T10:00:00",
        "confidence": 0.95
    })
    # 2. Exit at 10:10
    client.post("/events/ingest", json={
        "event_id": "evt_out_2",
        "store_id": "store_A",
        "camera_id": "cam_exit",
        "visitor_id": "visitor_out",
        "event_type": "EXIT",
        "timestamp": "2026-05-29T10:10:00",
        "confidence": 0.95
    })
    # 3. Re-entry at 10:30 (20 minutes later, outside 15-minute window)
    client.post("/events/ingest", json={
        "event_id": "evt_out_3",
        "store_id": "store_A",
        "camera_id": "cam_entry",
        "visitor_id": "visitor_out",
        "event_type": "ENTRY",
        "timestamp": "2026-05-29T10:30:00",
        "confidence": 0.95
    })

    db = TestingSessionLocal()
    sessions = db.query(models.VisitorSession).filter_by(visitor_id="visitor_out").all()
    # Should create a new session
    assert len(sessions) == 2
    db.close()

def test_pos_correlation():
    # 1. Ingest Entry
    client.post("/events/ingest", json={
        "event_id": "evt_pos_1",
        "store_id": "store_A",
        "camera_id": "cam_entry",
        "visitor_id": "visitor_pos",
        "event_type": "ENTRY",
        "timestamp": "2026-05-29T10:00:00"
    })
    # 2. Enter Billing Counter at 10:05
    client.post("/events/ingest", json={
        "event_id": "evt_pos_2",
        "store_id": "store_A",
        "camera_id": "cam_billing",
        "visitor_id": "visitor_pos",
        "event_type": "ZONE_ENTER",
        "zone_id": "billing_counter",
        "timestamp": "2026-05-29T10:05:00"
    })

    # 3. Ingest POS transaction occurring at 10:08 (within 5 mins of billing counter entry)
    pos_data = [{
        "store_id": "store_A",
        "amount": 250.0,
        "timestamp": "2026-05-29T10:08:00"
    }]
    client.post("/pos/ingest", json=pos_data)

    db = TestingSessionLocal()
    session = db.query(models.VisitorSession).filter_by(visitor_id="visitor_pos").first()
    # Session must be marked as converted
    assert session.converted is True
    db.close()

def test_store_metrics():
    # Setup database with some visitor sessions and POS data
    db = TestingSessionLocal()
    # Session 1: Converted
    s1 = models.VisitorSession(
        session_id="s1", visitor_id="v1", store_id="store_metrics",
        entry_time=datetime(2026, 5, 29, 10, 0, 0),
        exit_time=datetime(2026, 5, 29, 10, 20, 0),
        converted=True, is_staff=False
    )
    # Session 2: Unconverted
    s2 = models.VisitorSession(
        session_id="s2", visitor_id="v2", store_id="store_metrics",
        entry_time=datetime(2026, 5, 29, 10, 5, 0),
        exit_time=datetime(2026, 5, 29, 10, 15, 0),
        converted=False, is_staff=False
    )
    # Session 3: Staff (Should be excluded)
    s3 = models.VisitorSession(
        session_id="s3", visitor_id="staff_1", store_id="store_metrics",
        entry_time=datetime(2026, 5, 29, 10, 0, 0),
        exit_time=datetime(2026, 5, 29, 11, 0, 0),
        converted=False, is_staff=True
    )
    db.add_all([s1, s2, s3])
    db.commit()
    db.close()

    response = client.get("/stores/store_metrics/metrics?start_time=2026-05-29T09:00:00&end_time=2026-05-29T12:00:00")
    assert response.status_code == 200
    data = response.json()
    assert data["conversion_rate"] == 0.5  # 1 out of 2 non-staff sessions converted
    assert data["average_dwell_time_seconds"] == 900.0  # (20m + 10m)/2 = 15m = 900s
    assert data["total_unique_visitors"] == 2

def test_store_funnel():
    # Setup visitor sessions
    db = TestingSessionLocal()
    s1 = models.VisitorSession(
        session_id="fs1", visitor_id="fv1", store_id="store_funnel",
        entry_time=datetime(2026, 5, 29, 10, 0, 0), converted=True
    )
    s2 = models.VisitorSession(
        session_id="fs2", visitor_id="fv2", store_id="store_funnel",
        entry_time=datetime(2026, 5, 29, 10, 0, 0), converted=False
    )
    db.add_all([s1, s2])
    
    # Event data mapping
    # fv1 enters main floor and billing
    e1 = models.Event(
        event_id="fe1", store_id="store_funnel", camera_id="c1", visitor_id="fv1",
        event_type="ZONE_ENTER", zone_id="main_floor_zone", timestamp=datetime(2026, 5, 29, 10, 1, 0),
        confidence=0.9
    )
    e2 = models.Event(
        event_id="fe2", store_id="store_funnel", camera_id="c1", visitor_id="fv1",
        event_type="ZONE_ENTER", zone_id="billing_zone", timestamp=datetime(2026, 5, 29, 10, 5, 0),
        confidence=0.9
    )
    # fv2 only enters main floor
    e3 = models.Event(
        event_id="fe3", store_id="store_funnel", camera_id="c1", visitor_id="fv2",
        event_type="ZONE_ENTER", zone_id="main_floor_zone", timestamp=datetime(2026, 5, 29, 10, 2, 0),
        confidence=0.9
    )
    db.add_all([e1, e2, e3])
    db.commit()
    db.close()

    response = client.get("/stores/store_funnel/funnel?start_time=2026-05-29T09:00:00&end_time=2026-05-29T12:00:00")
    assert response.status_code == 200
    stages = response.json()["stages"]
    assert stages["1_entry"] == 2
    assert stages["2_main_floor"] == 2
    assert stages["3_billing"] == 1
    assert stages["4_transaction"] == 1

def test_store_heatmap_data_confidence():
    db = TestingSessionLocal()
    # Add 29 sessions (insufficient for confidence)
    for i in range(29):
        s = models.VisitorSession(
            session_id=f"hs_{i}", visitor_id=f"hv_{i}", store_id="store_heatmap",
            entry_time=datetime(2026, 5, 29, 10, 0, 0), is_staff=False
        )
        db.add(s)
        # Entry event
        e = models.Event(
            event_id=f"he_{i}", store_id="store_heatmap", camera_id="cam_main", visitor_id=f"hv_{i}",
            event_type="ZONE_ENTER", zone_id="aisle_1", timestamp=datetime(2026, 5, 29, 10, 1, 0),
            confidence=0.9
        )
        db.add(e)
    db.commit()
    db.close()

    # Heatmap should return data_confidence: False
    resp1 = client.get("/stores/store_heatmap/heatmap?start_time=2026-05-29T09:00:00&end_time=2026-05-29T12:00:00")
    assert resp1.status_code == 200
    assert resp1.json()["data_confidence"] is False

    # Add 1 more session (total 30)
    db = TestingSessionLocal()
    s = models.VisitorSession(
        session_id="hs_30", visitor_id="hv_30", store_id="store_heatmap",
        entry_time=datetime(2026, 5, 29, 10, 0, 0), is_staff=False
    )
    db.add(s)
    e = models.Event(
        event_id="he_30", store_id="store_heatmap", camera_id="cam_main", visitor_id="hv_30",
        event_type="ZONE_ENTER", zone_id="aisle_1", timestamp=datetime(2026, 5, 29, 10, 1, 0),
        confidence=0.9
    )
    db.add(e)
    db.commit()
    db.close()

    # Heatmap should now return data_confidence: True
    resp2 = client.get("/stores/store_heatmap/heatmap?start_time=2026-05-29T09:00:00&end_time=2026-05-29T12:00:00")
    assert resp2.status_code == 200
    assert resp2.json()["data_confidence"] is True
