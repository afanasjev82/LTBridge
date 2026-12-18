# Builds the page for a release. Windows and Linux get the same bytes from it.
# To change the Node version: change the tag and the digest here and node-version in
# .github/workflows/checks.yml, run "pnpm build:release", and commit all of it together.
# Digest: docker buildx imagetools inspect node:<tag> --format "{{.Manifest.Digest}}"
FROM node:24.24.0-bookworm-slim@sha256:115c0283a4266dd3efe6c0cd3841738842d8fd66fb8b4fd2eebbaee2ff7d27b8 AS build
ENV CI=true TZ=UTC
WORKDIR /src/frontend/web
COPY package.json ./
RUN npm install --global "$(node -p 'require("./package.json").packageManager.split("+")[0]')"
COPY . .
RUN pnpm install --frozen-lockfile --ignore-scripts
# scripts/notices.mjs writes the licence text to ../src/ltbridge_frontend/licenses/.
# That folder is outside the build context, so make it here. Only the page leaves the image.
RUN mkdir -p ../src/ltbridge_frontend/licenses
RUN pnpm build

FROM scratch
COPY --from=build /src/frontend/src/ltbridge_frontend/static/ /
