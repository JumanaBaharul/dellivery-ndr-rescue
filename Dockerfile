FROM python:3.12-slim
WORKDIR /app
RUN useradd --create-home rescue && mkdir /data && chown rescue /data
COPY agent.py desk.py server.py tms.py copy.txt brands.json index.html ./
ENV HOST=0.0.0.0 PORT=8080 DB=/data/rescue.db PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER rescue
EXPOSE 8080
CMD ["python","server.py"]