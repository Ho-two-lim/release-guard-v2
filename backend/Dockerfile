FROM registry.access.redhat.com/ubi9/python-312:latest
WORKDIR /opt/rg
# Repository source lives in src/; runtime layout is intentionally unchanged.
# Explicit file list excludes tests, local scripts, SQL, and credentials.
COPY src/rg.py src/model.py src/cluster.py src/probe.py src/store.py src/worker.py src/manager.py src/index.html /opt/rg/
ENV PYTHONDONTWRITEBYTECODE=1 RG_BUILT=1
EXPOSE 8080 9090
CMD ["python3", "-u", "/opt/rg/rg.py"]
