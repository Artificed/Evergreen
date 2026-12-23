FROM node:26.15.0-bookworm-slim@sha256:4a5807762790d6e489c993634938788d597859e636be4c5219f4f3690119ba2f AS page
#checkov:skip=CKV_DOCKER_2:It only runs on a developer's machine
#checkov:skip=CKV_DOCKER_3:It only runs on a developer's machine
WORKDIR /evergreen/frontend
COPY package.json package-lock.json .npmrc ./
COPY api-types/package.json api-types/
RUN npm ci

FROM page AS browser
#checkov:skip=CKV_DOCKER_2:It only runs tests on a developer's machine
#checkov:skip=CKV_DOCKER_3:It only runs tests on a developer's machine
ENV PLAYWRIGHT_BROWSERS_PATH=/browsers
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates
RUN npx playwright install --with-deps --only-shell
