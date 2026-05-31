# Store Intelligence System: CHOICES.md

This document outlines the key architectural decisions and engineering choices made for the Store Intelligence System.

## 1. Model & Tracker Selection
* **Choice**: YOLOv8-nano/small + ByteTrack
* **Rationale**:
  * **YOLOv8** provides state-of-the-art inference speeds suitable for CPU-only container execution.
  * **ByteTrack** associates bounding boxes based on Kalman filter prediction and intersection-over-union (IoU) overlap. This handles tracking through temporary occlusions (e.g. when customers walk behind product displays) without needing high-end GPUs.

---

## 2. Database Design & Session Schema
* **Choice**: SQLite Database with a dedicated `visitor_sessions` table
* **Rationale**:
  * **SQLite** is self-contained, requires no database service configuration, and stores data in a single file. This is ideal for containerized deployment with shared Docker volumes.
  * **Dedicated Sessions Table**: Instead of calculating visitor entry and exit sessions dynamically across millions of raw events on every GET request, we manage session records during event ingestion. This speeds up query times for conversion rates and funnel stages from $O(N)$ (where $N$ is number of events) to $O(1)$ database lookups.

---

## 3. API Architecture Choices
* **Choice**: FastAPI Framework + Custom JSON Logging Middleware
* **Rationale**:
  * **FastAPI** is asynchronous and automatically handles Pydantic schema validation for ingested events, ensuring that the tracking pipeline cannot inject malformed payloads.
  * **Custom Logging Middleware**: To satisfy production logging standards, request metadata (trace ID, store ID, endpoint, latency, and status code) is formatted as JSON and printed directly to `stdout`, allowing standard container collectors (like Fluentd or Logstash) to aggregate logs.

---

## 4. Visual Dashboard Selection
* **Choice**: Streamlit Web Dashboard
* **Rationale**:
  * **Streamlit** integrates with the Python data stack (pandas, requests), allowing real-time charts, metrics tables, and statistical confidence values to be rendered rapidly.
  * Running the dashboard as a separate service container (as defined in `docker-compose.yml`) separates the data display from ingestion, keeping the core API performant.
