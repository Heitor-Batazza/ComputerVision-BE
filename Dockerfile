FROM python:3.12-slim

WORKDIR /app
ENV PYTHONPATH=/app

COPY servidor/requirements.txt servidor/requirements.txt
RUN pip install --no-cache-dir -r servidor/requirements.txt fastapi==0.162.6 uvicorn==0.54.0

COPY servidor ./servidor
COPY db ./db

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "servidor.servidor:app", "--host", "0.0.0.0", "--port", "8000"]