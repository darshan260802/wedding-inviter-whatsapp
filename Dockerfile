FROM python:3.12-slim-bookworm
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
COPY pyproject.toml uv.lock ./
ENV PATH="/app/.venv/bin:$PATH" PLAYWRIGHT_BROWSERS_PATH=/opt/browsers INVITER_HEADLESS=0 TZ=Asia/Kolkata INVITER_HOME=/tmp/inviter
RUN apt-get update && apt-get install -y libatomic1 xauth xvfb && uv sync --locked --no-dev --group worker && playwright install --with-deps chromium --no-shell && chmod -R a+rX /opt/browsers
COPY *.py sample.pdf ./
COPY fonts/ ./fonts/
ENV HOME=/tmp
USER 10001
CMD ["xvfb-run","-a","python","-u","dispatch.py"]
