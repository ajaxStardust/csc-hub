FROM python:3.12-slim

WORKDIR /app
COPY csc_hub.py pyproject.toml README.md /app/

RUN pip install --no-cache-dir --no-deps .

ENTRYPOINT ["csc-hub"]
CMD ["--root", "/repos", "--output", "/out/index.html", "--serve", "--host", "0.0.0.0", "--port", "8105"]
