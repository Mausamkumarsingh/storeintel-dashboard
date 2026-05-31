from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime
from app.database import Base

class Event(Base):
    __tablename__ = "events"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String, unique=True, index=True, nullable=False)
    store_id = Column(String, index=True, nullable=False)
    camera_id = Column(String, nullable=False)
    visitor_id = Column(String, index=True, nullable=False)
    event_type = Column(String, nullable=False)  # ENTRY, EXIT, ZONE_ENTER, ZONE_EXIT, ZONE_DWELL, BILLING_QUEUE_JOIN, BILLING_QUEUE_ABANDON, REENTRY
    timestamp = Column(DateTime, index=True, nullable=False)
    zone_id = Column(String, nullable=True)
    dwell_time = Column(Float, nullable=True)
    is_staff = Column(Boolean, default=False)
    confidence = Column(Float, nullable=False)
    metadata_json = Column(String, nullable=True)  # Store custom attributes as a JSON string

class POSTransaction(Base):
    __tablename__ = "pos_transactions"

    id = Column(Integer, primary_key=True, index=True)
    store_id = Column(String, index=True, nullable=False)
    amount = Column(Float, nullable=False)
    timestamp = Column(DateTime, index=True, nullable=False)

class VisitorSession(Base):
    __tablename__ = "visitor_sessions"

    session_id = Column(String, primary_key=True, index=True, nullable=False)
    visitor_id = Column(String, index=True, nullable=False)
    store_id = Column(String, index=True, nullable=False)
    entry_time = Column(DateTime, index=True, nullable=False)
    exit_time = Column(DateTime, index=True, nullable=True)
    converted = Column(Boolean, default=False, nullable=False)
    is_staff = Column(Boolean, default=False, nullable=False)
