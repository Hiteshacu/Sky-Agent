FROM python:3.13-slim
WORKDIR /srv
COPY server/requirements.txt server/requirements.txt
RUN pip install --no-cache-dir -r server/requirements.txt
COPY server server
RUN useradd --system sky && mkdir /data && chown sky /data
USER sky
ENV SKY_DB=/data/sky.db
EXPOSE 8080
CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "8080"]
