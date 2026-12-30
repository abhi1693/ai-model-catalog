FROM node:24-bookworm-slim
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
RUN chown node:node /app
USER node
COPY --chown=node:node package.json package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY --chown=node:node dev.mjs next.config.ts tsconfig.json ./
COPY --chown=node:node src ./src
COPY --chown=node:node public ./public
CMD ["node", "dev.mjs"]
