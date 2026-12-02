FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir fastapi==0.162.6 uvicorn==0.54.0

COPY servidor ./servidor

EXPOSE 8000

CMD ["python", "servidor/servidor.py"]

