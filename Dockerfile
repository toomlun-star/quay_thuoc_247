FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

COPY . /app

EXPOSE 8088
CMD ["sh", "-c", "python app.py --host 0.0.0.0 --port ${PORT:-8088}"]
