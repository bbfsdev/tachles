FROM python:3.13-slim-trixie
RUN pip install --no-cache-dir cryptography==51.0.1 && mkdir /data && chown 1000:1000 /data
COPY slack.py kept.py manifest.yaml /
USER 1000:1000
CMD ["python", "-u", "/slack.py"]
