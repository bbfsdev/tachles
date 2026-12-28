FROM python:3.13-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
COPY fakegit.py /
CMD ["python", "-u", "/fakegit.py"]
