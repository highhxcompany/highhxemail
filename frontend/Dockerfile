# Production build. NEXT_PUBLIC_* vars are inlined into the JS bundle at
# `next build` time, not read at container start — so the API base URL
# MUST be passed as a build ARG (see docker-compose.yml's frontend
# `build.args`), not just as a runtime env var. Setting
# NEXT_PUBLIC_API_BASE_URL only in .env and expecting `docker compose up`
# to pick it up at runtime is the classic mistake that leaves a deployed
# build silently calling localhost.
FROM node:20-alpine AS builder

WORKDIR /app

ARG NEXT_PUBLIC_API_BASE_URL
ENV NEXT_PUBLIC_API_BASE_URL=${NEXT_PUBLIC_API_BASE_URL}

COPY package.json package-lock.json* ./
RUN npm install

COPY . .
# This project has no static assets, so public/ may not exist in a
# fresh checkout — Next.js doesn't require it, but the COPY below into
# the runner stage does (Docker's COPY fails on a missing source
# directory, unlike a missing file). Guarantee it exists regardless of
# what's actually checked into the repo, so this build can never break
# on that alone again.
RUN mkdir -p public
RUN npm run build

FROM node:20-alpine AS runner

WORKDIR /app
ENV NODE_ENV=production

COPY --from=builder /app/public ./public
COPY --from=builder /app/.next ./.next
COPY --from=builder /app/node_modules ./node_modules
COPY --from=builder /app/package.json ./package.json
COPY --from=builder /app/next.config.js ./next.config.js

EXPOSE 3000
CMD ["npm", "start"]
