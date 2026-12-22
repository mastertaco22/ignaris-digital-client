# The Ignaris Digital online server: the match server with the rules engine, online play only (IGNARIS_PUBLIC=1).
# Profiles, ratings and match history live in /data: mount a persistent volume there.
#   docker build -t ignaris-online .
#   docker run -p 8080:8080 -v ignaris-data:/data ignaris-online
# Put it behind HTTPS (most hosts do this for you), then give players the https:// address.
FROM python:3.12-slim

RUN useradd --create-home --uid 10001 ignaris && mkdir /data && chown ignaris /data
WORKDIR /srv
COPY engine/playtester ./engine/playtester
COPY server ./server
RUN cd engine/playtester && python build_assets.py && chown -R ignaris /srv

USER ignaris
ENV IGNARIS_PUBLIC=1 \
    IGNARIS_ONLINE_DATA=/data \
    IGNARIS_CLIENT_DATA=/data/cards \
    PORT=8080 \
    PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,os; urllib.request.urlopen('http://127.0.0.1:%s/api/info' % os.environ['PORT'], timeout=4)"
CMD ["python", "server/run_server.py"]
