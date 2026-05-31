from fastapi import FastAPI, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from datetime import datetime
import os
import uuid
import time
import json
import csv
from starlette.middleware.base import BaseHTTPMiddleware

from app import models, crud, metrics
from app.database import engine, get_db
from app.config import settings

# Initialize database schemas
models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="Store Intelligence API", version="1.0.0")

# Global degradation flag for simulating 503 Service Unavailable
DEGRADED_STATE = {"active": False}

class StructuredLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        trace_id = request.headers.get("X-Trace-ID", str(uuid.uuid4()))
        start_time = time.perf_counter()

        # Parse store_id from path if applicable (e.g. /stores/store_001/...)
        store_id = None
        path_parts = request.url.path.strip("/").split("/")
        if len(path_parts) >= 2 and path_parts[0] == "stores":
            store_id = path_parts[1]

        # Check for simulated degradation
        if DEGRADED_STATE["active"] and not request.url.path.endswith("/health/toggle-degrade"):
            process_time = (time.perf_counter() - start_time) * 1000.0
            log_data = {
                "trace_id": trace_id,
                "store_id": store_id,
                "endpoint": request.url.path,
                "latency_ms": round(process_time, 2),
                "status_code": 503
            }
            print(json.dumps(log_data))
            return JSONResponse(
                status_code=503,
                content={"detail": "Service Temporarily Unavailable (Simulated Graceful Degradation)"}
            )

        try:
            response = await call_next(request)
            status_code = response.status_code
        except Exception as e:
            status_code = 500
            response = JSONResponse(status_code=500, content={"detail": "Internal Server Error"})

        process_time = (time.perf_counter() - start_time) * 1000.0
        log_data = {
            "trace_id": trace_id,
            "store_id": store_id,
            "endpoint": request.url.path,
            "latency_ms": round(process_time, 2),
            "status_code": status_code
        }
        print(json.dumps(log_data))
        
        response.headers["X-Trace-ID"] = trace_id
        return response

app.add_middleware(StructuredLoggingMiddleware)

# Startup routine to load historical layout and POS transactions
@app.on_event("startup")
def startup_populate_data():
    db = next(get_db())
    try:
        # 1. Load layout
        layout = metrics.load_store_layout()
        if layout:
            print(f"Loaded store layouts for {len(layout)} stores.")
            
        # 2. Check and load POS CSV file
        pos_path = settings.POS_FILE_PATH
        if os.path.exists(pos_path):
            print(f"Found POS transaction file at: {pos_path}. Pre-populating...")
            transactions = []
            with open(pos_path, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    transactions.append({
                        "store_id": row["store_id"],
                        "amount": float(row["amount"]),
                        "timestamp": row["timestamp"]
                    })
            inserted = crud.bulk_insert_pos(db, transactions)
            print(f"Pre-populated {inserted} POS transactions.")
    except Exception as e:
        print("Startup data pre-population warning:", e)
    finally:
        db.close()

# Models for Request Ingestion
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any, List

class EventIngestModel(BaseModel):
    event_id: str
    store_id: str
    camera_id: str
    visitor_id: str
    event_type: str
    timestamp: str
    zone_id: Optional[str] = None
    dwell_time: Optional[float] = None
    is_staff: Optional[bool] = False
    confidence: Optional[float] = 1.0
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict)

class POSTransactionModel(BaseModel):
    store_id: str
    amount: float
    timestamp: str

# API Endpoints
@app.post("/events/ingest", status_code=201)
def ingest_event(event: EventIngestModel, db: Session = Depends(get_db)):
    try:
        crud.create_event(db, event.dict())
        return {"status": "success", "event_id": event.event_id}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/pos/ingest", status_code=201)
def ingest_pos_transactions(transactions: List[POSTransactionModel], db: Session = Depends(get_db)):
    try:
        tx_list = [tx.dict() for tx in transactions]
        inserted = crud.bulk_insert_pos(db, tx_list)
        return {"status": "success", "inserted_count": inserted}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.get("/stores/{id}/metrics")
def get_store_metrics(
    id: str,
    start_time: Optional[str] = Query(None, description="ISO format start time"),
    end_time: Optional[str] = Query(None, description="ISO format end time"),
    db: Session = Depends(get_db)
):
    try:
        st = datetime.fromisoformat(start_time.replace("Z", "+00:00")) if start_time else None
        et = datetime.fromisoformat(end_time.replace("Z", "+00:00")) if end_time else None
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Use ISO format (e.g. YYYY-MM-DDTHH:MM:SS)")
        
    return metrics.calculate_metrics(db, id, st, et)

@app.get("/stores/{id}/funnel")
def get_store_funnel(
    id: str,
    start_time: Optional[str] = Query(None, description="ISO format start time"),
    end_time: Optional[str] = Query(None, description="ISO format end time"),
    db: Session = Depends(get_db)
):
    try:
        st = datetime.fromisoformat(start_time.replace("Z", "+00:00")) if start_time else None
        et = datetime.fromisoformat(end_time.replace("Z", "+00:00")) if end_time else None
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Use ISO format (e.g. YYYY-MM-DDTHH:MM:SS)")
        
    return metrics.calculate_funnel(db, id, st, et)

@app.get("/stores/{id}/heatmap")
def get_store_heatmap(
    id: str,
    start_time: Optional[str] = Query(None, description="ISO format start time"),
    end_time: Optional[str] = Query(None, description="ISO format end time"),
    db: Session = Depends(get_db)
):
    try:
        st = datetime.fromisoformat(start_time.replace("Z", "+00:00")) if start_time else None
        et = datetime.fromisoformat(end_time.replace("Z", "+00:00")) if end_time else None
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Use ISO format (e.g. YYYY-MM-DDTHH:MM:SS)")
        
    return metrics.calculate_heatmap(db, id, st, et)

@app.get("/stores/{id}/anomalies")
def get_store_anomalies(
    id: str,
    start_time: Optional[str] = Query(None, description="ISO format start time"),
    end_time: Optional[str] = Query(None, description="ISO format end time"),
    db: Session = Depends(get_db)
):
    try:
        st = datetime.fromisoformat(start_time.replace("Z", "+00:00")) if start_time else None
        et = datetime.fromisoformat(end_time.replace("Z", "+00:00")) if end_time else None
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Use ISO format (e.g. YYYY-MM-DDTHH:MM:SS)")
        
    return metrics.calculate_anomalies(db, id, st, et)

@app.get("/health")
def health_check(db: Session = Depends(get_db)):
    try:
        # 1. Verify database connection
        from sqlalchemy import text
        db.execute(text("SELECT 1"))
        
        # 2. Check for stale camera feed (no events in the last 5 minutes)
        latest_event = db.query(models.Event).order_by(models.Event.timestamp.desc()).first()
        
        feed_status = "healthy"
        feed_latency_seconds = None
        
        if latest_event:
            # Calculate difference in seconds
            now = datetime.now()
            diff = (now - latest_event.timestamp).total_seconds()
            feed_latency_seconds = round(diff, 1)
            # If the last event is older than 5 minutes (300 seconds), mark as stale
            if diff > 300:
                feed_status = "stale"
        else:
            feed_status = "no_events_recorded"
            
        return {
            "status": "healthy",
            "database": "connected",
            "feed_status": feed_status,
            "feed_latency_seconds": feed_latency_seconds
        }
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Database connection error: {str(e)}")

@app.post("/health/toggle-degrade")
def toggle_degraded_state():
    DEGRADED_STATE["active"] = not DEGRADED_STATE["active"]
    return {"status": "success", "simulated_degradation": DEGRADED_STATE["active"]}
