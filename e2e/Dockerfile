ARG PW_VERSION
FROM mcr.microsoft.com/playwright:v${PW_VERSION}-noble
ARG PW_VERSION
WORKDIR /e2e
COPY package.json package-lock.json ./
RUN npm ci
# La imagen y @playwright/test tienen que ser la misma version (si no, faltan los navegadores).
RUN test "$(npx playwright --version)" = "Version ${PW_VERSION}"
