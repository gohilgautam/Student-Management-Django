# Repository-root build. Keep in sync with Student-API-Deployment/Student-API-Deployment/Dockerfile.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore
WORKDIR /app
COPY Student-API-Deployment/Student-API-Deployment/requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home --uid 10001 appuser
COPY Student-API-Deployment/Student-API-Deployment/manage.py ./
COPY Student-API-Deployment/Student-API-Deployment/student_management/ ./student_management/
COPY Student-API-Deployment/Student-API-Deployment/students/ ./students/
COPY Student-API-Deployment/Student-API-Deployment/deploy/probe.py ./deploy/probe.py
# Use temporary, build-only values. collectstatic does not connect to PostgreSQL.
RUN APP_ENV=compose DB_NAME=build DB_HOST=localhost DB_USER=build \
    DB_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')" \
    DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(64))')" \
    JWT_SIGNING_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(64))')" \
    python manage.py collectstatic --noinput
ENV APP_ENV=production
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=20s --timeout=9s --start-period=15s --retries=3 CMD ["python", "deploy/probe.py"]
CMD ["sh", "-c", "export SITE_HOST=$RENDER_EXTERNAL_HOSTNAME && python manage.py migrate --noinput && exec gunicorn student_management.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 60 --no-control-socket"]
