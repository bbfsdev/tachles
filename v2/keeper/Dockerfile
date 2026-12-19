FROM python:3.12-slim
RUN useradd -m keeper && mkdir /data && chown keeper /data
USER keeper
COPY keeper.py /app/
CMD ["python", "-u", "/app/keeper.py"]
