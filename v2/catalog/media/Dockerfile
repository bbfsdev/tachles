FROM python:3.13-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/* && mkdir /data && chown 1000:1000 /data
COPY media.py /
USER 1000:1000
CMD ["python", "-u", "/media.py"]
