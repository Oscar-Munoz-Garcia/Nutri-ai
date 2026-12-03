# Imagen ligera de Python 3.11 (la misma versión que en local)
FROM python:3.11-slim

WORKDIR /app

# Sin archivos .pyc y con los logs al momento
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Dependencias de Python (todas tienen ruedas precompiladas: no hace falta compilador)
COPY requirements.txt .
RUN pip install -r requirements.txt

# Código de la aplicación
COPY . .

EXPOSE 8080

# --proxy-headers: detrás del proxy de Fly.io la app ve https y la IP real del visitante
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers", "--forwarded-allow-ips", "*"]
