FROM python:3.11-slim

# Prevent Python from buffering stdout/stderr logs and writing .pyc files
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    API_PORT=8080

WORKDIR /app

# Install minimal system dependencies required by scientific/ML packages
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies first to leverage Docker layer caching
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r /app/requirements.txt

# Copy project source code and trained model artifacts
COPY src /app/src
COPY artifacts /app/artifacts
COPY frontend /app/frontend

EXPOSE 8080

# Run FastAPI application using uvicorn
CMD ["sh", "-c", "uvicorn src.api.app:app --host 0.0.0.0 --port ${API_PORT}"]