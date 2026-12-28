FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir torch==2.7.1 torchvision==0.22.1 --index-url https://download.pytorch.org/whl/cpu
RUN pip install --no-cache-dir 'detikzify[legacy] @ git+https://github.com/potamides/DeTikZify@13ac429925f0125ce5117676450134f400499d0d'
WORKDIR /work
