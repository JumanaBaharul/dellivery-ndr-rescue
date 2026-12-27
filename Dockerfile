FROM python:3.12-slim
WORKDIR /app
RUN useradd --create-home rescue && mkdir /data && chown rescue /data
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py ./
COPY rescue/ ./rescue/
COPY config/ ./config/
COPY frontend/ ./frontend/
ENV HOST=0.0.0.0 PORT=8080 DB=/data/rescue.db PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER rescue
EXPOSE 8080
CMD ["python","server.py"]
