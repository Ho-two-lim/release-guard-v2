FROM registry.access.redhat.com/ubi9/python-312:1@sha256:6a56afa30bbafbda620f5c72de6b74272fd55efe7a2790432f6f33c1bf214485
WORKDIR /opt/rg
# Repository source lives in src/; runtime layout is intentionally unchanged.
# Explicit file list excludes tests, local scripts, SQL, and credentials.
COPY src/rg.py src/model.py src/cluster.py src/probe.py src/store.py src/worker.py src/manager.py src/index.html /opt/rg/
ENV PYTHONDONTWRITEBYTECODE=1 RG_BUILT=1
EXPOSE 8080 9090
CMD ["python3", "-u", "/opt/rg/rg.py"]
