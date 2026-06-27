#!/bin/bash
# web-start.sh - OKX Web panel control
set -e
case "${1:-help}" in
    start)
        echo "[WebPanel] Starting via systemd..."
        sudo systemctl start okx-quant-web
        systemctl status okx-quant-web --no-pager 2>&1 | head -5
        ;;
    stop)
        echo "[WebPanel] Stopping..."
        sudo systemctl stop okx-quant-web
        ;;
    restart)
        echo "[WebPanel] Restarting..."
        sudo systemctl restart okx-quant-web
        ;;
    status)
        systemctl status okx-quant-web --no-pager 2>&1 | head -20
        ;;
    logs)
        journalctl -u okx-quant-web -n 50 -f
        ;;
    *)
        echo "Usage: $0 {start|stop|restart|status|logs}"
        exit 1
        ;;
esac
