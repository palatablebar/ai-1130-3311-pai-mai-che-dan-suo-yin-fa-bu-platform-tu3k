FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/src
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src ./src
COPY sample_data ./sample_data
COPY tests ./tests
COPY pyproject.toml .
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "rebuild_console.api:app", "--host", "0.0.0.0", "--port", "8000"]
