FROM python:3.12-slim

# System deps (lxml for python-docx speed, curl for healthcheck)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl cron \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Streamlit dashboard port
EXPOSE 8501

# Default command runs the dashboard; the nightly pipeline is triggered
# either by host cron (recommended, see README) or `docker compose run pipeline`.
CMD ["streamlit", "run", "src/dashboard.py", "--server.port=8501", "--server.address=0.0.0.0"]
