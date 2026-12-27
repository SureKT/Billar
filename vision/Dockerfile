# Servicio de visión (cámara → turnos). Imagen aparte: OpenCV no entra en la de la app.
# Contexto de build: esta carpeta (vision/).
FROM python:3.12-slim
WORKDIR /srv/vision
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./
ENV PYTHONUNBUFFERED=1
CMD ["python", "servicio.py"]
