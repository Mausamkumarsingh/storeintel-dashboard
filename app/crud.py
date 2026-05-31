import uuid
from datetime import datetime, timedelta
import json
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_, desc
from app import models

def get_event_by_id(db: Session, event_id: str):
    return db.query(models.Event).filter(models.Event.event_id == event_id).first()

def get_active_session(db: Session, visitor_id: str, store_id: str):
    return db.query(models.VisitorSession).filter(
        models.VisitorSession.visitor_id == visitor_id,
        models.VisitorSession.store_id == store_id,
        models.VisitorSession.exit_time.is_(None)
    ).first()

def get_recent_exited_session(db: Session, visitor_id: str, store_id: str, before_time: datetime, max_window_minutes: int = 15):
    min_exit_time = before_time - timedelta(minutes=max_window_minutes)
    return db.query(models.VisitorSession).filter(
        models.VisitorSession.visitor_id == visitor_id,
        models.VisitorSession.store_id == store_id,
        models.VisitorSession.exit_time.isnot(None),
        models.VisitorSession.exit_time >= min_exit_time,
        models.VisitorSession.exit_time <= before_time
    ).order_by(desc(models.VisitorSession.exit_time)).first()

def create_event(db: Session, event_dict: dict) -> models.Event:
    # 1. Idempotency Check
    existing_event = get_event_by_id(db, event_dict["event_id"])
    if existing_event:
        return existing_event

    # 2. Parse timestamps
    ts_str = event_dict["timestamp"]
    if isinstance(ts_str, str):
        # Handle ISO format
        if "T" in ts_str:
            ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        else:
            ts = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")
    else:
        ts = ts_str

    # 3. Create Event Object
    db_event = models.Event(
        event_id=event_dict["event_id"],
        store_id=event_dict["store_id"],
        camera_id=event_dict["camera_id"],
        visitor_id=event_dict["visitor_id"],
        event_type=event_dict["event_type"],
        timestamp=ts,
        zone_id=event_dict.get("zone_id"),
        dwell_time=event_dict.get("dwell_time"),
        is_staff=event_dict.get("is_staff", False),
        confidence=event_dict.get("confidence", 1.0),
        metadata_json=json.dumps(event_dict.get("metadata", {}))
    )
    db.add(db_event)
    db.commit()
    db.refresh(db_event)

    # 4. Update Visitor Session
    visitor_id = db_event.visitor_id
    store_id = db_event.store_id
    event_type = db_event.event_type

    active_session = get_active_session(db, visitor_id, store_id)

    if active_session:
        # Update staff status if detected as staff in any event
        if db_event.is_staff:
            active_session.is_staff = True
            
        if event_type == "EXIT":
            active_session.exit_time = ts
            db.commit()
    else:
        # Re-entry logic: Check if we can reuse a recently exited session (within 15 minutes)
        if event_type != "EXIT":
            recent_session = get_recent_exited_session(db, visitor_id, store_id, ts, max_window_minutes=15)
            if recent_session:
                # Reopen session
                recent_session.exit_time = None
                if db_event.is_staff:
                    recent_session.is_staff = True
                db.commit()
            else:
                # Create a new session
                new_session = models.VisitorSession(
                    session_id=str(uuid.uuid4()),
                    visitor_id=visitor_id,
                    store_id=store_id,
                    entry_time=ts,
                    exit_time=None,
                    converted=False,
                    is_staff=db_event.is_staff
                )
                db.add(new_session)
                db.commit()

    return db_event

def bulk_insert_pos(db: Session, transactions: list[dict]):
    inserted_count = 0
    for tx in transactions:
        ts_str = tx["timestamp"]
        if isinstance(ts_str, str):
            if "T" in ts_str:
                ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            else:
                ts = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")
        else:
            ts = ts_str

        # Simple deduplication based on matching store, amount, timestamp
        existing = db.query(models.POSTransaction).filter(
            models.POSTransaction.store_id == tx["store_id"],
            models.POSTransaction.amount == tx["amount"],
            models.POSTransaction.timestamp == ts
        ).first()

        if not existing:
            db_tx = models.POSTransaction(
                store_id=tx["store_id"],
                amount=tx["amount"],
                timestamp=ts
            )
            db.add(db_tx)
            inserted_count += 1
            
    db.commit()
    
    # Run conversion correlation engine
    correlate_sessions_with_pos(db)
    return inserted_count

def correlate_sessions_with_pos(db: Session, store_id: str = None):
    # Fetch all unconverted visitor sessions
    query = db.query(models.VisitorSession).filter(
        models.VisitorSession.converted == False,
        models.VisitorSession.is_staff == False
    )
    if store_id:
        query = query.filter(models.VisitorSession.store_id == store_id)
    
    sessions = query.all()
    if not sessions:
        return

    for session in sessions:
        # Find billing zone entry events for this visitor at this store during the session
        # Billing zones are typically identified by zone name "billing" or events "BILLING_QUEUE_JOIN"
        billing_events = db.query(models.Event).filter(
            models.Event.visitor_id == session.visitor_id,
            models.Event.store_id == session.store_id,
            models.Event.timestamp >= session.entry_time,
            or_(
                models.Event.event_type == "BILLING_QUEUE_JOIN",
                and_(
                    models.Event.event_type == "ZONE_ENTER",
                    models.Event.zone_id.like("%billing%")
                )
            )
        ).all()

        if not billing_events:
            continue

        # Check if there is any POS transaction in the 5 minutes *after* any billing zone entry
        for event in billing_events:
            window_start = event.timestamp
            window_end = event.timestamp + timedelta(minutes=5)

            matching_tx = db.query(models.POSTransaction).filter(
                models.POSTransaction.store_id == session.store_id,
                models.POSTransaction.timestamp >= window_start,
                models.POSTransaction.timestamp <= window_end
            ).first()

            if matching_tx:
                session.converted = True
                db.commit()
                break # Converted session, move to next
