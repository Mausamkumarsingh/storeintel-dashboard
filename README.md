# 🛍️ StoreIntel: Real-Time Computer Vision & POS Attribution Engine for Retail Analytics

StoreIntel is an AI-powered retail intelligence platform that transforms raw CCTV footage into actionable business insights. The system combines Computer Vision, Visitor Tracking, POS Attribution, and Real-Time Analytics to help retailers understand customer behavior, measure conversion rates, monitor operational efficiency, and detect anomalies inside physical stores.

---

## 🚀 Key Features

### 👥 Visitor Detection & Tracking

* YOLOv8-based person detection
* ByteTrack multi-object tracking
* Entry and Exit detection
* Visitor session management
* Re-entry identification and session restoration

### 🏪 Store Intelligence

* Zone-based customer movement analysis
* Average dwell time calculation
* Visitor funnel tracking
* Queue monitoring and abandonment detection
* Heatmap generation for customer engagement

### 💳 POS Attribution Engine

* Correlates POS transactions with visitor sessions
* Calculates offline conversion rates
* Associates purchases with billing-zone activity
* Tracks customer journey from entry to purchase

### 🚨 Operational Monitoring

* Queue spike detection
* Conversion drop alerts
* Out-of-hours activity monitoring
* Stale camera feed detection
* Real-time anomaly reporting

### 📊 Interactive Dashboard

* Real-time retail analytics
* Conversion funnel visualization
* Zone heatmap analytics
* Queue monitoring dashboard
* Operational anomaly alerts

---

## 🏗️ System Architecture

```text
CCTV Video Streams
        │
        ▼
YOLOv8 + ByteTrack
Detection & Tracking
        │
        ▼
Event Generation
(JSONL Event Stream)
        │
        ▼
FastAPI Event Ingestion
        │
        ▼
SQLite Database
        │
        ├───────────────► POS Transaction Correlation
        │
        ▼
Analytics Engine
(Metrics + Funnel + Heatmaps + Anomalies)
        │
        ▼
REST API
        │
        ▼
Streamlit Dashboard
```

---

## 🧠 Core Technologies

| Component             | Technology              |
| --------------------- | ----------------------- |
| Object Detection      | YOLOv8                  |
| Multi-Object Tracking | ByteTrack               |
| Backend API           | FastAPI                 |
| Database              | SQLite (WAL Mode)       |
| Dashboard             | Streamlit               |
| Containerization      | Docker & Docker Compose |
| Testing               | Pytest                  |
| Data Validation       | Pydantic                |

---

## 📂 Project Structure

```text
storeintel/
├── app/
├── pipeline/
├── dashboard/
├── tests/
├── docs/
│   ├── DESIGN.md
│   └── CHOICES.md
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
└── README.md
```

---

## 🔌 API Endpoints

### Event Ingestion

* POST `/events/ingest`
* POST `/pos/ingest`

### Analytics

* GET `/stores/{id}/metrics`
* GET `/stores/{id}/funnel`
* GET `/stores/{id}/heatmap`
* GET `/stores/{id}/anomalies`

### Health Monitoring

* GET `/health`

---

## 📈 Business Metrics

The platform computes:

* Unique Visitors
* Offline Conversion Rate
* Average Dwell Time
* Queue Depth
* Queue Abandonment Rate
* Zone Engagement Score
* Purchase Attribution
* Visitor Funnel Drop-offs

---

## ⚙️ Running Locally

### Clone Repository

```bash
git clone <repository-url>
cd storeintel
```

### Install Dependencies

```bash
pip install -r requirements.txt
```

### Start API

```bash
uvicorn app.main:app --reload
```

### Start Dashboard

```bash
streamlit run dashboard/app.py
```

---

## 🐳 Docker Deployment

```bash
docker compose up --build
```

The command starts:

* FastAPI Backend
* Analytics Engine
* Dashboard Services

---

## 🧪 Testing

```bash
pytest
```

Current test coverage includes:

* Event ingestion
* Session tracking
* POS correlation
* Funnel analytics
* Re-entry handling
* Queue monitoring
* Anomaly detection

---

## 🎯 North Star Metric

**Offline Store Conversion Rate**

```text
Conversion Rate =
Visitors Completing Purchase
───────────────────────────
Total Unique Visitors
```

StoreIntel is designed to improve the accuracy and actionability of this metric through computer vision, visitor analytics, and transaction attribution.

---

## 👨‍💻 Author

**Mausam Kumar**
Computer Science Engineering
Chandigarh University

Built for the Purplle Tech Challenge 2026.
