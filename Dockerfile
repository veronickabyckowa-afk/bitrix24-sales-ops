FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN useradd --create-home appuser && mkdir /data && chown appuser /data
USER appuser
ENV HOST=0.0.0.0 DB_PATH=/data/sales.sqlite3
EXPOSE 8000
CMD ["python", "-m", "app.server"]
