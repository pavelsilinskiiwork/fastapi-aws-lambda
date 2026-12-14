# The service packaged for AWS Lambda.
# Lambda Web Adapter (an extension copied into the image) turns Lambda invocations into HTTP requests to the app, so
# main.py runs unchanged. Outside Lambda the adapter does not start, so this image also runs locally with `docker run`.
# Build from the repository root:  docker build -f deploy/aws/Dockerfile --build-arg GIT_SHA=<commit> .
FROM python:3.12-slim

COPY --from=public.ecr.aws/awsguru/aws-lambda-adapter:1.0.0 /lambda-adapter /opt/extensions/lambda-adapter

WORKDIR /app

# The commit is baked into the image, so /version reports exactly what was built.
ARG GIT_SHA=dev
ENV GIT_SHA=${GIT_SHA} \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8080 \
    AWS_LWA_READINESS_CHECK_PATH=/health

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py .

CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT}"]
