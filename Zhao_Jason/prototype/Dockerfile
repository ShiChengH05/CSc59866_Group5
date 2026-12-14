# One image for the intake program, the worker, and the dashboard (each runs a different command).
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py schema.sql ./
ENV PYTHONUNBUFFERED=1
