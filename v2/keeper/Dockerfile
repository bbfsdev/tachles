FROM python:3.12-slim
RUN useradd -m keeper && mkdir /recipes && chown keeper /recipes
USER keeper
COPY keeper.py lock.py files.py mail.py timers.py events.py hours.py pages.py /app/
COPY recipes /app/recipes
COPY pages /app/pages
CMD ["python", "-u", "/app/keeper.py"]
