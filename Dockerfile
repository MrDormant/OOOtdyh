FROM python:3.12-slim

WORKDIR /app

RUN useradd --create-home --uid 10001 appuser \
    && pip install --no-cache-dir --upgrade pip

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

USER appuser
EXPOSE 8080

CMD ["python", "-m", "app"]
