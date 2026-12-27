FROM python:3.13-slim-trixie
RUN mkdir /data && chown 1000:1000 /data
COPY github.py /
USER 1000:1000
CMD ["python", "-u", "/github.py"]
