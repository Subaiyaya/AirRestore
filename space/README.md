---
title: AirRestore
sdk: docker
app_port: 7860
---
# AirRestore trial

For a separate Space, use a clean export of the reviewed repository. Place space/Dockerfile at the export root and use this file as its README.md. Keep space/app.py in place. Never copy private configs, audio or weights. The default CPU build downloads the pinned Overtone checkpoint on demand.

Accepts one mono/stereo 44.1 or 48 kHz PCM16, PCM24 or float32 WAV up to 20 seconds and 8 MiB. The service uses temporary files, no persistent audio cache, no arbitrary local paths or URL fetching. The hosting provider may process request logs. Before public access, configure rate limits and resource limits, verify upload deletion, review provider terms and test actual proxy timeouts.

