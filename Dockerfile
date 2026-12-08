# PLC ST Auto Web UI(D1)
#   docker build -t plc-st .
#   docker run --rm -p 127.0.0.1:8765:8765 plc-st          # 開 http://127.0.0.1:8765
#   docker run --rm -p 127.0.0.1:8765:8765 -e OPENAI_API_KEY plc-st   # 伺服器端金鑰(UI 不填 API Key 時使用)
#   docker run --rm -v "$PWD:/work" --user "$(id -u):$(id -g)" plc-st plc-st check /work/main.st
# Web UI 沒有登入驗證:-p 請綁 127.0.0.1,不要直接對外開放。
ARG PYTHON_IMAGE=python:3.12-slim

FROM ${PYTHON_IMAGE} AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY plc_st ./plc_st
RUN pip wheel --no-deps --wheel-dir /dist .

FROM ${PYTHON_IMAGE}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY --from=build /dist /dist
RUN pip install "$(ls /dist/plc_st_auto-*.whl)[xsd]" && rm -rf /dist \
 && useradd --create-home --uid 10001 plc
COPY examples /opt/plc-st/examples
USER plc
WORKDIR /work
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/profiles', timeout=4)"]
CMD ["plc-st", "serve", "--host", "0.0.0.0", "--port", "8765"]
