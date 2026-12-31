FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -u 10001 -M vault
COPY *.py *.sql *.html *.css app.js ats.js extractor.json ./
RUN mkdir -p /app/var && chown vault /app/var
USER vault
CMD ["python","-m","uvicorn","main:app","--host","0.0.0.0","--no-access-log"]


