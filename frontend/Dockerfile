ARG NODE_IMAGE=node:24-bookworm-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202
FROM --platform=$BUILDPLATFORM ${NODE_IMAGE} AS source
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
RUN chown node:node /app
USER node
COPY --chown=node:node package.json package-lock.json ./
RUN --mount=type=cache,target=/home/node/.npm,uid=1000,gid=1000 \
    npm ci --ignore-scripts --no-audit --no-fund
COPY --chown=node:node next.config.ts tsconfig.json ./
COPY --chown=node:node src ./src
COPY --chown=node:node public ./public

FROM source AS development
COPY --chown=node:node dev.mjs ./
CMD ["node", "dev.mjs"]

FROM source AS build
RUN NEXT_STANDALONE=1 npm run build && rm -rf .next/standalone/node_modules/@img

# Standalone tracing copies the build host's native image libraries.
FROM --platform=$BUILDPLATFORM ${NODE_IMAGE} AS native
WORKDIR /app
COPY package.json package-lock.json ./
ARG TARGETARCH
RUN --mount=type=cache,target=/root/.npm \
    case "$TARGETARCH" in amd64) cpu=x64 ;; arm64) cpu=arm64 ;; *) exit 1 ;; esac && \
    npm ci --cpu="$cpu" --os=linux --libc=glibc --omit=dev --ignore-scripts --no-audit --no-fund && \
    test -d "node_modules/@img/sharp-linux-$cpu"

FROM ${NODE_IMAGE} AS production
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1 NODE_ENV=production HOSTNAME=0.0.0.0 PORT=3000
COPY --from=build /app/.next/standalone ./
COPY --from=native /app/node_modules/@img ./node_modules/@img
COPY --from=build /app/.next/static ./.next/static
COPY --from=build /app/public ./public
USER 1000:1000
EXPOSE 3000
CMD ["node", "server.js"]
