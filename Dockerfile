FROM python:3.11-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src
COPY src /app/src
EXPOSE 22230
CMD ["python", "-m", "sortfolio", "--db", "/app/var/floor.db", "serve", "--host", "0.0.0.0", "--port", "22230"]
