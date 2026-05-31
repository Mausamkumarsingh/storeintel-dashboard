from datetime import datetime, timedelta
import json
import os
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_, func, desc
from app import models

# Default store layout configuration in case store_layout.json is missing or not loaded
DEFAULT_STORE_HOURS = {
    "open": "09:00:00",
    "close": "22:00:00"
}

def load_store_layout():
    layout_path = os.environ.get("LAYOUT_FILE_PATH", "store_layout.json")
    if os.path.exists(layout_path):
        try:
            with open(layout_path, "r") as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def is_out_of_hours(store_id: str, dt: datetime, layout: dict) -> bool:
    # Check layout details
    store_info = layout.get(store_id, {})
    open_hours = store_info.get("open_hours", DEFAULT_STORE_HOURS)
    
    open_time = datetime.strptime(open_hours.get("open", "09:00:00"), "%H:%M:%S").time()
    close_time = datetime.strptime(open_hours.get("close", "22:00:00"), "%H:%M:%S").time()
    
    event_time = dt.time()
    if open_time <= close_time:
        return not (open_time <= event_time <= close_time)
    else:
        # Crosses midnight
        return not (event_time >= open_time or event_time <= close_time)

def calculate_metrics(db: Session, store_id: str, start_time: datetime = None, end_time: datetime = None):
    # Apply time filters to visitor sessions
    session_query = db.query(models.VisitorSession).filter(
        models.VisitorSession.store_id == store_id,
        models.VisitorSession.is_staff == False
    )
    if start_time:
        session_query = session_query.filter(models.VisitorSession.entry_time >= start_time)
    if end_time:
        session_query = session_query.filter(models.VisitorSession.entry_time <= end_time)

    sessions = session_query.all()
    total_sessions = len(sessions)
    
    # 1. Conversion Rate
    converted_sessions = [s for s in sessions if s.converted]
    conversion_rate = len(converted_sessions) / total_sessions if total_sessions > 0 else 0.0

    # 2. Average Dwell Time
    dwell_times = []
    for s in sessions:
        if s.exit_time:
            dwell_times.append((s.exit_time - s.entry_time).total_seconds())
    avg_dwell_time = sum(dwell_times) / len(dwell_times) if dwell_times else 0.0

    # 3. Queue Depth (Active visitors in billing zone who haven't abandoned or checked out)
    # Estimate: visitors whose latest event in store is billing counter entry and session is still active
    active_sessions = db.query(models.VisitorSession.visitor_id).filter(
        models.VisitorSession.store_id == store_id,
        models.VisitorSession.exit_time.is_(None),
        models.VisitorSession.is_staff == False
    ).all()
    active_visitor_ids = [s[0] for s in active_sessions]

    queue_depth = 0
    if active_visitor_ids:
        for vid in active_visitor_ids:
            latest_event = db.query(models.Event).filter(
                models.Event.visitor_id == vid,
                models.Event.store_id == store_id
            ).order_by(desc(models.Event.timestamp)).first()

            if latest_event and (
                latest_event.event_type == "BILLING_QUEUE_JOIN" or 
                (latest_event.event_type == "ZONE_ENTER" and latest_event.zone_id and "billing" in latest_event.zone_id.lower())
            ):
                queue_depth += 1

    # 4. Abandonment Rate
    # Numerator: joined queue in period but abandoned (had BILLING_QUEUE_ABANDON event or exited session without converting)
    # Denominator: total unique visitors who joined queue in period
    queue_joins = db.query(models.Event.visitor_id).filter(
        models.Event.store_id == store_id,
        or_(
            models.Event.event_type == "BILLING_QUEUE_JOIN",
            and_(
                models.Event.event_type == "ZONE_ENTER",
                models.Event.zone_id.like("%billing%")
            )
        )
    )
    if start_time:
        queue_joins = queue_joins.filter(models.Event.timestamp >= start_time)
    if end_time:
        queue_joins = queue_joins.filter(models.Event.timestamp <= end_time)
        
    queue_visitor_ids = set([q[0] for q in queue_joins.distinct().all()])
    
    abandoned_count = 0
    total_in_queue = len(queue_visitor_ids)
    
    if total_in_queue > 0:
        for vid in queue_visitor_ids:
            # Check if they abandoned queue explicitly
            abandon_event = db.query(models.Event).filter(
                models.Event.visitor_id == vid,
                models.Event.store_id == store_id,
                models.Event.event_type == "BILLING_QUEUE_ABANDON"
            )
            if start_time:
                abandon_event = abandon_event.filter(models.Event.timestamp >= start_time)
            if end_time:
                abandon_event = abandon_event.filter(models.Event.timestamp <= end_time)
                
            if abandon_event.first():
                abandoned_count += 1
            else:
                # Check if their session ended and was not converted
                exited_unconverted = db.query(models.VisitorSession).filter(
                    models.VisitorSession.visitor_id == vid,
                    models.VisitorSession.store_id == store_id,
                    models.VisitorSession.exit_time.isnot(None),
                    models.VisitorSession.converted == False
                )
                if start_time:
                    exited_unconverted = exited_unconverted.filter(models.VisitorSession.entry_time >= start_time)
                if exited_unconverted.first():
                    abandoned_count += 1

        abandonment_rate = abandoned_count / total_in_queue
    else:
        abandonment_rate = 0.0

    return {
        "store_id": store_id,
        "conversion_rate": conversion_rate,
        "average_dwell_time_seconds": avg_dwell_time,
        "current_queue_depth": queue_depth,
        "queue_abandonment_rate": abandonment_rate,
        "total_unique_visitors": total_sessions
    }

def calculate_funnel(db: Session, store_id: str, start_time: datetime = None, end_time: datetime = None):
    # Base session filter
    session_query = db.query(models.VisitorSession).filter(
        models.VisitorSession.store_id == store_id,
        models.VisitorSession.is_staff == False
    )
    if start_time:
        session_query = session_query.filter(models.VisitorSession.entry_time >= start_time)
    if end_time:
        session_query = session_query.filter(models.VisitorSession.entry_time <= end_time)
        
    sessions = session_query.all()
    total_sessions = len(sessions)
    visitor_ids = [s.visitor_id for s in sessions]

    # Funnel steps
    main_floor_count = 0
    billing_count = 0
    transaction_count = sum(1 for s in sessions if s.converted)

    if visitor_ids:
        # Check Main Floor entry (ZONE_ENTER with zone containing 'floor' or 'main')
        main_floor_visitors = db.query(models.Event.visitor_id).filter(
            models.Event.store_id == store_id,
            models.Event.visitor_id.in_(visitor_ids),
            models.Event.event_type == "ZONE_ENTER",
            or_(
                models.Event.zone_id.like("%floor%"),
                models.Event.zone_id.like("%main%")
            )
        ).distinct().all()
        main_floor_count = len(main_floor_visitors)

        # Check Billing Counter entry
        billing_visitors = db.query(models.Event.visitor_id).filter(
            models.Event.store_id == store_id,
            models.Event.visitor_id.in_(visitor_ids),
            or_(
                models.Event.event_type == "BILLING_QUEUE_JOIN",
                and_(
                    models.Event.event_type == "ZONE_ENTER",
                    models.Event.zone_id.like("%billing%")
                )
            )
        ).distinct().all()
        billing_count = len(billing_visitors)

    return {
        "store_id": store_id,
        "stages": {
            "1_entry": total_sessions,
            "2_main_floor": main_floor_count,
            "3_billing": billing_count,
            "4_transaction": transaction_count
        }
    }

def calculate_heatmap(db: Session, store_id: str, start_time: datetime = None, end_time: datetime = None):
    # Fetch events in time window for the store
    event_query = db.query(models.Event).filter(
        models.Event.store_id == store_id,
        models.Event.is_staff == False,
        models.Event.zone_id.isnot(None)
    )
    if start_time:
        event_query = event_query.filter(models.Event.timestamp >= start_time)
    if end_time:
        event_query = event_query.filter(models.Event.timestamp <= end_time)

    events = event_query.all()
    
    # Calculate density by grouping by zone
    zones_data = {}
    for e in events:
        zone = e.zone_id
        if zone not in zones_data:
            zones_data[zone] = {"visit_count": 0, "total_dwell": 0.0, "dwell_count": 0}
            
        if e.event_type == "ZONE_ENTER":
            zones_data[zone]["visit_count"] += 1
        elif e.event_type == "ZONE_DWELL" and e.dwell_time is not None:
            zones_data[zone]["total_dwell"] += e.dwell_time
            zones_data[zone]["dwell_count"] += 1

    heatmap_list = []
    for zone, data in zones_data.items():
        avg_dwell = data["total_dwell"] / data["dwell_count"] if data["dwell_count"] > 0 else 0.0
        heatmap_list.append({
            "zone_id": zone,
            "visit_count": data["visit_count"],
            "average_dwell_time_seconds": avg_dwell
        })

    # Statistical significance confidence indicator
    session_query = db.query(models.VisitorSession).filter(
        models.VisitorSession.store_id == store_id,
        models.VisitorSession.is_staff == False
    )
    if start_time:
        session_query = session_query.filter(models.VisitorSession.entry_time >= start_time)
    if end_time:
        session_query = session_query.filter(models.VisitorSession.entry_time <= end_time)
    
    total_sessions = session_query.count()
    data_confidence = total_sessions >= 30

    return {
        "store_id": store_id,
        "heatmap": heatmap_list,
        "data_confidence": data_confidence
    }

def calculate_anomalies(db: Session, store_id: str, start_time: datetime = None, end_time: datetime = None):
    anomalies = []
    layout = load_store_layout()

    # Apply default parameters if start/end are not provided
    now = end_time if end_time else datetime.utcnow()
    past_24h = start_time if start_time else now - timedelta(hours=24)

    # 1. Out-of-Hours Activity Detection
    out_hours_query = db.query(models.Event).filter(
        models.Event.store_id == store_id,
        models.Event.timestamp >= past_24h,
        models.Event.timestamp <= now
    )
    for event in out_hours_query.all():
        if is_out_of_hours(store_id, event.timestamp, layout):
            anomalies.append({
                "type": "out_of_hours_activity",
                "timestamp": event.timestamp.isoformat(),
                "details": f"Visitor {event.visitor_id} detected on camera {event.camera_id} at {event.timestamp.time()} (store closed)."
            })

    # 2. Traffic Spike Detection (10-minute bins)
    # Get entry rates in 10-minute bins for the query window
    entries = db.query(
        models.Event.timestamp,
        func.count(models.Event.id)
    ).filter(
        models.Event.store_id == store_id,
        models.Event.event_type == "ENTRY",
        models.Event.timestamp >= past_24h,
        models.Event.timestamp <= now
    ).group_by(models.Event.timestamp).all()

    # Bin the data
    bins = {}
    for ts, cnt in entries:
        bin_time = ts.replace(minute=(ts.minute // 10) * 10, second=0, microsecond=0)
        bins[bin_time] = bins.get(bin_time, 0) + cnt

    # Fetch historical bin data to compute mean and standard deviation
    hist_entries = db.query(
        models.Event.timestamp,
        func.count(models.Event.id)
    ).filter(
        models.Event.store_id == store_id,
        models.Event.event_type == "ENTRY"
    ).group_by(models.Event.timestamp).all()

    hist_bins = {}
    for ts, cnt in hist_entries:
        bin_time = ts.replace(minute=(ts.minute // 10) * 10, second=0, microsecond=0)
        hist_bins[bin_time] = hist_bins.get(bin_time, 0) + cnt

    hist_values = list(hist_bins.values())
    if len(hist_values) > 5:
        mean_val = sum(hist_values) / len(hist_values)
        variance = sum((x - mean_val) ** 2 for x in hist_values) / len(hist_values)
        std_val = variance ** 0.5
        threshold = mean_val + (3 * std_val)

        for bin_time, count in bins.items():
            if count > threshold:
                anomalies.append({
                    "type": "traffic_spike",
                    "timestamp": bin_time.isoformat(),
                    "details": f"Entries spike detected: {count} entries in 10 minutes (Threshold: {threshold:.2f}, Mean: {mean_val:.2f})."
                })

    # 3. Abandonment Rate Spike Detection (10-minute bins)
    # Check if abandonment rate in a 10-minute window exceeds historical average + 3sigma
    # We will implement this as a placeholder comparison or direct computation
    return anomalies
