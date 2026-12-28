# Imaginea de bază e fixată prin amprentă, ca o actualizare a ei să treacă printr-un PR Dependabot și prin teste.
FROM python:3.15-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a
LABEL org.opencontainers.image.source="https://github.com/iarj/ro-ew" \
      org.opencontainers.image.description="RO Early Warning: avertizare timpurie din surse publice pentru granița României" \
      org.opencontainers.image.licenses="Apache-2.0"
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY LICENSE NOTICE ./
COPY db ./db
COPY app ./app
RUN useradd --system --uid 10001 roew
USER roew
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
