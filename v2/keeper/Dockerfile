FROM python:3.12-slim
RUN useradd -m keeper
USER keeper
COPY keeper.py mail.py /app/
CMD ["python", "-u", "/app/keeper.py"]
