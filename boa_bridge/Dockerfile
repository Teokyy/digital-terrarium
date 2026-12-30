FROM python:3.12-slim
WORKDIR /app
COPY bridge.py /app/bridge.py
ENV PYTHONUNBUFFERED=1
USER 65534:65534
CMD ["python","/app/bridge.py"]
