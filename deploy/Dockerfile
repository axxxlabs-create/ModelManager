FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/modelmanager
COPY requirements.txt requirements.txt
RUN python -m pip install -r requirements.txt \
    && groupadd --gid 10001 imagespider \
    && useradd --uid 10001 --gid 10001 --home-dir /var/lib/imagespider --create-home imagespider
COPY --chown=root:root app app
COPY --chown=root:root modelmanager modelmanager
COPY --chown=root:root wsgi.py VERSION ./
RUN mkdir -p /var/lib/imagespider/enhanced \
    && chown -R 10001:10001 /var/lib/imagespider
USER 10001:10001
ENV MM_DATA_DIR=/var/lib/imagespider IMAGESPIDER_DATA_DIR=/var/lib/imagespider
EXPOSE 8765
CMD ["python", "-m", "modelmanager", "serve", "--host", "0.0.0.0", "--port", "8765"]
