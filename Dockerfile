FROM python:3.11-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src
COPY src ./src
COPY configs ./configs
COPY sample_data ./sample_data
COPY tests ./tests
RUN mkdir /app/state && chown 10001:10001 /app/state
USER 10001:10001
EXPOSE 8000
CMD ["python3", "-m", "wardrobetrim", "serve", "--seed", "--host", "0.0.0.0"]
