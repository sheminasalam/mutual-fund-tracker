FROM ghcr.io/home-assistant/base:latest

ARG BUILD_VERSION
ARG BUILD_ARCH

LABEL \
  io.hass.type="app" \
  io.hass.version="${BUILD_VERSION}" \
  io.hass.arch="${BUILD_ARCH}"

RUN apk add --no-cache python3 tzdata py3-pillow font-dejavu

WORKDIR /app
COPY app.py /app/app.py
COPY nav_source_manager.py /app/nav_source_manager.py
COPY portfolio_monthly.py /app/portfolio_monthly.py
COPY www /app/www
COPY run.sh /run.sh
RUN chmod +x /run.sh

EXPOSE 8099
CMD ["/run.sh"]
