# Isolated Python for analysis scripts.
# Compose starts this with no network. It only sees the shared /sandbox folder.
FROM python:3.12-slim

WORKDIR /opt/sandbox
COPY requirements.txt /opt/sandbox/requirements.txt
RUN pip install --no-cache-dir -r /opt/sandbox/requirements.txt
COPY server.py /opt/sandbox/server.py

ENV SANDBOX_ROOT=/sandbox/runs
ENV MPLBACKEND=Agg
ENV PYTHONDONTWRITEBYTECODE=1

RUN mkdir -p /sandbox/runs
CMD ["python", "-u", "/opt/sandbox/server.py"]
