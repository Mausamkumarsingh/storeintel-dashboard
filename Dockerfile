FROM python:3.12-slim

WORKDIR /workspace

# Install system dependencies if needed (e.g. gcc for compiling dependencies)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Copy and install python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source code
COPY app/ ./app/

# Expose port 8000
EXPOSE 8000

# Environment variables
ENV PORT=8000
ENV HOST=0.0.0.0
ENV DATABASE_URL=sqlite:///./data/store_intelligence.db
ENV LAYOUT_FILE_PATH=./data/store_layout.json
ENV POS_FILE_PATH=./data/pos_transactions.csv

# Command to run FastAPI server
CMD ["sh", "-c", "uvicorn app.main:app --host $HOST --port $PORT"]
