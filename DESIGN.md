# Store Intelligence System: DESIGN.md

This document describes the design architecture, core algorithms, schema mappings, and AI-assisted decisions for the Store Intelligence System.

## 1. System Design

The system runs three main pipelines: a Computer Vision (CV) Tracking Pipeline, a FastAPI Ingestion API, and a Streamlit Business Intelligence Dashboard.

```mermaid
graph TD
    A[CCTV Video Streams] -->|YOLOv8 + ByteTrack| B(CV Processing & Tracking)
    B -->|Upper-Torso HSV Histogram| C{Staff Filter}
    C -->|Staff Event| D[FastAPI /events/ingest]
    C -->|Customer Event| D
    D -->|Deduplication & Re-entry Logic| E[(SQLite Database)]
    F[POS Transaction CSV] -->|Startup Sync| E
    E -->|Analytics Query Builder| G[API Metrics & Funnel Endpoints]
    G -->|JSON Response| H[Streamlit Dashboard Web App]
```

### 1.1. Core Ingest and Query Cycle
1. **CV Processing**: YOLOv8 detects bounding boxes for persons, and ByteTrack handles frame-to-frame multi-object tracking.
2. **Event Generation**: Coordinates of the bounding box bottom-center are checked against zone boundaries from `store_layout.json` via polygon point containment (`cv2.pointPolygonTest`).
3. **API Ingestion**: The API exposes a `POST /events/ingest` endpoint. Deduplication is enforced on `event_id`.
4. **Session Management**: During event ingestion, the system tracks active visitor sessions. An active session begins at the initial store entry (`ENTRY` event) and closes upon exit (`EXIT` event).
5. **POS-to-Visitor Correlation**: The conversion engine runs on transaction ingestion. For each transaction at time $T$, we check if any non-staff visitor entered the billing zone in the window $[T - 5\text{ mins}, T]$. Matching sessions are marked as `converted = True`.

---

## 2. Technical Mechanisms

### 2.1. Staff Detection Strategy
To set `"is_staff"` to `true` or `false` on visitor tracks:
* **Uniform Color Profiling**: The upper-torso region (top 30% of the person's bounding box) is cropped and converted to the HSV color space.
* **Histogram Classification**: A color profile distance is computed against the standard uniform profile. Average HSV differences below a distance threshold classify the visitor as staff.
* **Spatial Exceptions**: Visitors spending $>30$ minutes continuously in employee-only areas (e.g., behind counters) without checkouts are marked as staff.

### 2.2. Re-entry State Machine
* **Caching**: Visitor tracking signatures (feature embeddings) and exit timestamps are cached upon exit.
* **Re-entry Checking**: If a tracking signature matches a cached signature (cosine similarity $>0.85$) within 15 minutes of their exit, a `REENTRY` event is emitted. The system retains the original `visitor_id` and reopens their active session by setting `exit_time = NULL`.

```
[Store Area] -> (Exit Camera) -> Cache signature & exit time -> [Outside Store]
                                                                     |
[Active Session] <- Reopen Session <- (Entry Camera) < 15 mins? <----+
```

### 2.3. Health Monitoring & Stale-Feed Detection
* **Database Verification**: The `/health` endpoint executes a database query (`SELECT 1`) to ensure active pool connectivity.
* **Camera Feed Latency Check**: The health check queries the latest ingested event in the database and calculates the latency compared to the current server system time.
* **Stale Feed Flagging**: If the latest tracking event is older than 5 minutes (300 seconds), it returns `"feed_status": "stale"` in the JSON response, enabling operational monitoring of frozen or disconnected cameras.

---

## 3. AI-Assisted Decisions

The following prompt logs illustrate where AI generation was critiqued and adjusted:

### Prompt 1: Event Schema & Deduplication
* **Prompt**: *"Design a FastAPI endpoint to ingest person tracking events with idempotency."*
* **Critique**: The initial output lacked a session state tracking layer. We modified it to update an active `visitor_sessions` database table, allowing funnel and conversion metrics to be queried efficiently.

### Prompt 2: POS Correlation Window
* **Prompt**: *"Write a query to match transactions to visitors inside a retail store."*
* **Critique**: The first code matched any visitor currently in the store to a transaction. We restricted matches to visitors who entered the billing zone specifically in the 5-minute window before the transaction, matching the actual checkout process.
