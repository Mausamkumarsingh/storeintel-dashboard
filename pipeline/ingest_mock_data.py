import requests
import json
from datetime import datetime, timedelta
import random

API_URL = "http://localhost:8000"

def ingest_mock_data():
    print("Ingesting mock store data to FastAPI backend...")
    
    # 1. Ingest POS transactions
    pos_data = []
    base_time = datetime.now() - timedelta(hours=2)
    for i in range(12):
        tx_time = base_time + timedelta(minutes=i*10)
        pos_data.append({
            "store_id": "store_A",
            "amount": round(random.uniform(20.0, 150.0), 2),
            "timestamp": tx_time.strftime("%Y-%m-%dT%H:%M:%SZ")
        })
    
    try:
        r = requests.post(f"{API_URL}/pos/ingest", json=pos_data)
        print("POS Ingestion Status:", r.status_code, r.json())
    except Exception as e:
        print("Failed to connect to API. Is the FastAPI backend running?", e)
        return

    # 2. Ingest Visitor Events
    # We will generate 35 visitors to meet the heatmap data confidence threshold (>= 30)
    for visitor_idx in range(1, 36):
        visitor_id = f"visitor_{visitor_idx:03d}"
        
        # Decide if this visitor converts
        converts = (visitor_idx % 3 == 0) # 33% conversion rate
        is_staff = (visitor_idx == 35) # Let visitor 35 be staff
        
        entry_time = base_time + timedelta(minutes=visitor_idx * 3)
        exit_time = entry_time + timedelta(minutes=random.randint(5, 25))
        
        # Event 1: ENTRY
        evt_entry = {
            "event_id": f"evt_{visitor_id}_entry",
            "store_id": "store_A",
            "camera_id": "cam_entry",
            "visitor_id": visitor_id,
            "event_type": "ENTRY",
            "timestamp": entry_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "is_staff": is_staff,
            "confidence": 0.95
        }
        requests.post(f"{API_URL}/events/ingest", json=evt_entry)
        
        # Event 2: ZONE_ENTER (Main floor)
        evt_main = {
            "event_id": f"evt_{visitor_id}_main",
            "store_id": "store_A",
            "camera_id": "cam_floor",
            "visitor_id": visitor_id,
            "event_type": "ZONE_ENTER",
            "zone_id": "entrance",
            "timestamp": (entry_time + timedelta(seconds=30)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "is_staff": is_staff,
            "confidence": 0.92
        }
        requests.post(f"{API_URL}/events/ingest", json=evt_main)
        
        # Event 3: ZONE_ENTER (Billing checkout) - only if they buy something
        if converts and not is_staff:
            evt_billing = {
                "event_id": f"evt_{visitor_id}_billing",
                "store_id": "store_A",
                "camera_id": "cam_billing",
                "visitor_id": visitor_id,
                "event_type": "ZONE_ENTER",
                "zone_id": "checkout",
                "timestamp": (exit_time - timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "is_staff": is_staff,
                "confidence": 0.94
            }
            requests.post(f"{API_URL}/events/ingest", json=evt_billing)
            
        # Event 4: EXIT
        evt_exit = {
            "event_id": f"evt_{visitor_id}_exit",
            "store_id": "store_A",
            "camera_id": "cam_exit",
            "visitor_id": visitor_id,
            "event_type": "EXIT",
            "timestamp": exit_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "is_staff": is_staff,
            "confidence": 0.96
        }
        requests.post(f"{API_URL}/events/ingest", json=evt_exit)

    print("Successfully ingested mock events for 35 visitors.")

if __name__ == "__main__":
    ingest_mock_data()
