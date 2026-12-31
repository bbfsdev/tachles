FROM python:3.13-slim-trixie
RUN pip install --no-cache-dir cryptography==51.0.1 && mkdir /data && chown 1000:1000 /data
COPY shortlinks.py kept.py /
USER 1000:1000
CMD ["python", "-u", "/shortlinks.py"]
