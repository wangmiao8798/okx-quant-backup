#!/bin/bash
# Process guardian + account monitor
PID_FILE="/opt/okx_quant/data/run.pid"
LOG_FILE="/opt/okx_quant/data/monitor.log"
ENGINE_DIR="/opt/okx_quant"

log() { echo "[$(date)] $1" >> "$LOG_FILE"; }

# 1. Account monitoring
/opt/okx_quant/venv/bin/python3 /opt/okx_quant/monitor_account.py >> "$LOG_FILE" 2>&1

# 2. Engine check
if [ -f "$PID_FILE" ]; then
    PID=$(cat "$PID_FILE")
    if [ -n "$PID" ] && kill -0 "$PID" 2>/dev/null; then
        exit 0
    fi
fi

# 3. Auto restart
cd "$ENGINE_DIR" && nohup venv/bin/python3 main.py > /dev/null 2>&1 &
echo $! > "$PID_FILE"
log "Engine restarted PID=$(cat $PID_FILE)"
