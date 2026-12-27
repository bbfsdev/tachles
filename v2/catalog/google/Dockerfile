FROM python:3.13-slim-trixie
RUN mkdir /data && chown 1000:1000 /data
COPY google.py /
USER 1000:1000
CMD ["python", "-u", "/google.py"]
