# syntax=docker/dockerfile:1.7
FROM node:22-alpine AS dependencies
WORKDIR /app
COPY package.json ./
RUN --mount=type=cache,target=/root/.npm npm install

FROM node:22-alpine AS builder
WORKDIR /app
ARG NEXT_PUBLIC_DIALOGIX_API_URL=http://localhost:8000/api/v1
ENV NEXT_PUBLIC_DIALOGIX_API_URL=${NEXT_PUBLIC_DIALOGIX_API_URL}
COPY --from=dependencies /app/node_modules ./node_modules
COPY . .
RUN npm run build

FROM node:22-alpine AS runtime
WORKDIR /app
ENV NODE_ENV=production \
    PORT=3000 \
    HOSTNAME=0.0.0.0

COPY --from=builder --chown=node:node /app/package.json ./package.json
COPY --from=builder --chown=node:node /app/node_modules ./node_modules
COPY --from=builder --chown=node:node /app/.next ./.next
COPY --from=builder --chown=node:node /app/public ./public

EXPOSE 3000
USER node
CMD ["npm", "run", "start"]

