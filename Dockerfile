FROM python:3.11
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr tesseract-ocr-eng tesseract-ocr-rus tesseract-ocr-tur poppler-utils fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
COPY --from=node:24.19.0-bookworm-slim /usr/local/bin/node /usr/local/bin/node
WORKDIR /app
COPY requirements.txt .
COPY vendor/aiogram_compat ./vendor/aiogram_compat
RUN python vendor/aiogram_compat/verify_upstream.py
RUN pip install --upgrade pip setuptools && pip install -r requirements.txt && pip check
RUN python -m venv /opt/velia-vision \
    && /opt/velia-vision/bin/pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.8.0 \
    && /opt/velia-vision/bin/pip install --no-cache-dir transformers==4.53.3 Pillow safetensors \
    && /opt/velia-vision/bin/python -c "from huggingface_hub import snapshot_download; snapshot_download(repo_id='HuggingFaceTB/SmolVLM-256M-Instruct', revision='03ba0073fef899ac2cac7e7f8c15e6711b5ff32f',local_dir='/opt/velia-vision-model',allow_patterns=['*.json','*.safetensors','*.jinja','*.txt'],ignore_patterns=['onnx/*','*.bin'])"
COPY . .
RUN node --test agent_core/superagent/chat/bridge.test.mjs
RUN ls -la /app
RUN ls -la /app/db || echo "NO DB FOLDER"
RUN ls -la /app/bot/
ENV PYTHONPATH=/app
RUN pip install supervisor --break-system-packages
RUN mkdir -p /etc/supervisor/conf.d
COPY supervisord.conf /etc/supervisor/conf.d/supervisord.conf
CMD ["supervisord", "-c", "/etc/supervisor/conf.d/supervisord.conf"]
