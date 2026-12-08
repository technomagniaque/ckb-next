# Image d'analyse statique iCUE (Ghidra sans interface), Debian 13.
FROM debian:trixie
ARG GHIDRA_URL=https://github.com/NationalSecurityAgency/ghidra/releases/download/Ghidra_12.2_build/ghidra_12.2_PUBLIC_20261016.zip
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      openjdk-25-jdk-headless unzip curl ca-certificates python3 binutils file \
    && rm -rf /var/lib/apt/lists/*
RUN curl -fsSL -o /tmp/g.zip "$GHIDRA_URL" && unzip -q /tmp/g.zip -d /opt && rm /tmp/g.zip \
    && ln -s /opt/ghidra_* /opt/ghidra
RUN useradd -u 1000 -m re
USER re
WORKDIR /w
ENV GHIDRA_HOME=/opt/ghidra JAVA_HOME=/usr/lib/jvm/java-25-openjdk-amd64
