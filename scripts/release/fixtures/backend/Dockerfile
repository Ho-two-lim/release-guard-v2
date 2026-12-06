FROM registry.access.redhat.com/ubi9/python-312@sha256:5a0471c98fc10017d011c16b7615cd1d7f157d796f89eb4900ca0dc6c87384cf

USER root
WORKDIR /opt/fixture
COPY server.py .
RUN chgrp -R 0 /opt/fixture && chmod -R g=u /opt/fixture
USER 1001
EXPOSE 8080
CMD ["python3", "server.py"]
