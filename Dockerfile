# Compilation de la page React
FROM node:24-slim AS web
WORKDIR /web
COPY frontend-react/package.json frontend-react/package-lock.json ./
RUN npm ci
COPY frontend-react/ ./
RUN npm run build

FROM python:3.13-slim

WORKDIR /app

# Installer dépendances système si nécessaire
RUN apt-get update && apt-get install -y build-essential libpq-dev

COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt

COPY . /app/

# Hors de /app, que docker-compose remplace par le dossier du projet
COPY --from=web /web/dist /srv/web
ENV WEB_DIR=/srv/web

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
