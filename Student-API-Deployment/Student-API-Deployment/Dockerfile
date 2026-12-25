FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
ENV PIP_ROOT_USER_ACTION=ignore
WORKDIR /app
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home --uid 10001 appuser
COPY manage.py ./
COPY student_management/ ./student_management/
COPY students/ ./students/
COPY deploy/probe.py ./deploy/probe.py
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
CMD ["gunicorn", "student_management.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2", "--timeout", "30", "--no-control-socket", "--error-logfile", "-"]
