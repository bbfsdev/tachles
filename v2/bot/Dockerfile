FROM python:3.12-slim
RUN useradd -m bot
USER bot
COPY bridge.py /app/
CMD ["python", "-u", "/app/bridge.py"]
