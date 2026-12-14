FROM ghcr.io/maziggy/bambuddy@sha256:807f67511fa8c2b644b09de50a5d41794372214d00bd04fda59f576d9958d280
COPY patch_status.py /tmp/printlab-patch-status.py
RUN python /tmp/printlab-patch-status.py && rm /tmp/printlab-patch-status.py
COPY printlab_monitor.py /app/backend/app/services/printlab_monitor.py
COPY patch_monitor.py /tmp/printlab-patch-monitor.py
RUN python /tmp/printlab-patch-monitor.py && rm /tmp/printlab-patch-monitor.py
