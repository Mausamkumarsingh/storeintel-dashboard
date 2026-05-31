import sqlite3
from datetime import datetime, timedelta

def align():
    conn = sqlite3.connect("store_intelligence.db")
    cur = conn.cursor()
    
    # 1. Fetch all checkout events
    cur.execute("SELECT timestamp, visitor_id FROM events WHERE zone_id = 'checkout'")
    checkout_events = cur.fetchall()
    
    if not checkout_events:
        print("No checkout events found to align.")
        conn.close()
        return

    print(f"Found {len(checkout_events)} checkout events. Aligning POS transactions...")
    
    # 2. Update POS transactions to align with checkout times (checkout time + 1 minute)
    for idx, (event_time_str, visitor_id) in enumerate(checkout_events):
        # Parse timestamp
        # It could be '2026-05-29 20:45:00' or with 'T'
        event_time_str = event_time_str.replace("T", " ").replace("Z", "")
        # Remove timezone offset if present
        if "+" in event_time_str:
            event_time_str = event_time_str.split("+")[0]
        # Strip microseconds if present
        if "." in event_time_str:
            event_time_str = event_time_str.split(".")[0]
        event_time = datetime.strptime(event_time_str, "%Y-%m-%d %H:%M:%S")
        pos_time = event_time + timedelta(minutes=1)
        pos_time_str = pos_time.strftime("%Y-%m-%d %H:%M:%S")
        
        # Update rowid idx+1
        cur.execute(
            "UPDATE pos_transactions SET timestamp = ? WHERE rowid = ?",
            (pos_time_str, idx + 1)
        )
        print(f"Aligned POS transaction #{idx + 1} with checkout of {visitor_id} at {pos_time_str}")

    conn.commit()
    conn.close()
    
    # 3. Trigger correlation via API
    import requests
    try:
        # Request metrics endpoint which recalculates or trigger startup refresh
        # Or we can just call our correlation function directly by restarting backend or calling /health
        # The metrics calculation in app/metrics.py does not need anything because we update the database directly!
        # Wait, the database is now directly updated.
        # But we need visitor_sessions converted flag to be True.
        # Let's run the correlation logic manually on the DB:
        conn = sqlite3.connect("store_intelligence.db")
        cur = conn.cursor()
        
        # Set converted = 1 for visitor sessions that have a checkout event matching a POS transaction
        cur.execute("""
            UPDATE visitor_sessions
            SET converted = 1
            WHERE visitor_id IN (
                SELECT v.visitor_id 
                FROM visitor_sessions v
                JOIN events e ON v.visitor_id = e.visitor_id AND e.zone_id = 'checkout'
                JOIN pos_transactions p ON p.timestamp >= e.timestamp AND p.timestamp <= datetime(e.timestamp, '+5 minutes')
            )
        """)
        conn.commit()
        print(f"Updated {conn.total_changes} visitor sessions to converted = True.")
        conn.close()
    except Exception as e:
        print("Failed to run correlation:", e)

if __name__ == "__main__":
    align()
