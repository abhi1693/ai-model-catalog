FROM --platform=$BUILDPLATFORM node:26.15.1-alpine3.25@sha256:5f34ae846dc28d3666d2929d94301a3cf79ca946c36f467525ee869dfb171e33 AS source
USER node
WORKDIR /home/node
RUN mkdir docs
WORKDIR /home/node/docs
COPY --chown=node:node docs/package*.json ./
RUN --mount=type=cache,target=/home/node/.npm,uid=1000,gid=1000 \
    npm ci --omit=dev --ignore-scripts --no-audit --no-fund
COPY --chown=node:node frontend/openapi.json /home/node/frontend/openapi.json
COPY --chown=node:node frontend/src/catalog/footer/ /home/node/frontend/src/catalog/footer/
COPY --chown=node:node frontend/src/ui/ /home/node/frontend/src/ui/
COPY --chown=node:node docs/*.js docs/site.cjs ./
COPY --chown=node:node docs/src/ ./src/
COPY --chown=node:node docs/static/ ./static/
COPY --chown=node:node docs/content/ ./content/

FROM source AS development
COPY --chown=node:node .github/release-notes/ /home/node/.github/release-notes/
CMD ["npm", "start", "--", "--host", "0.0.0.0", "--port", "3100", "--no-open"]

FROM source AS build
COPY --chown=node:node docs/scripts/ ./scripts/
ARG CATALOG_API
ARG CATALOG_SITE_URL
ARG CATALOG_DOCS_URL
ARG DOCS_GTM_ID
ARG CATALOG_RELEASE
RUN npm run build

FROM caddy:2-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0 AS production
COPY docs/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /home/node/docs/build/ /srv/models/
USER 1000:1000
EXPOSE 8080
