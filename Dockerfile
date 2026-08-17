FROM python:3.11-slim

WORKDIR /app

# Install build dependencies for psycopg2 and other packages
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Define default PORT. Production platforms like Render will override this.
ENV PORT=8000
EXPOSE 8000

# Run FastAPI app with Uvicorn, binding to 0.0.0.0, dynamically using PORT and WORKERS env variables
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers ${WORKERS:-1}"]
