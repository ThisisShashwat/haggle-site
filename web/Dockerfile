# The haggle web app: Django served by gunicorn. Postgres runs outside this container (DATABASE_URL).
FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv

ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/venv PATH="/venv/bin:$PATH"
WORKDIR /app

# Dependencies first, so a code change does not reinstall them.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# The code, the Tailwind CSS (the CLI is downloaded, used, then deleted) and the static files.
COPY . .
RUN python manage.py tailwind build && rm -rf .django_tailwind_cli && python manage.py collectstatic --noinput

RUN useradd --system --create-home haggle
USER haggle
EXPOSE 8000
# No access log on purpose: it would store visitors' IP addresses.
CMD ["sh", "-c", ": \"${DATABASE_URL:?set DATABASE_URL to the Postgres database}\" && python manage.py migrate --noinput && exec gunicorn config.wsgi --bind 0.0.0.0:${PORT:-8000} --workers ${WEB_CONCURRENCY:-3} --threads ${WEB_THREADS:-4}"]
