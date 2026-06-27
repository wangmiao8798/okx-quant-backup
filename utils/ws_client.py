#!/usr/bin/env python3
"""OKX WebSocket 行情客户端"""
import json, time, threading
import urllib.request, ssl

try:
    import websocket
except ImportError:
    websocket = None

from utils.logger import get_logger


class WSMarketClient:
    """WebSocket 行情订阅 - OKX V5 Public Channel"""

    def __init__(self, symbol: str = "BTC-USDT-SWAP"):
        self.log = get_logger("ws_market")
        self._symbol = symbol
        self._latest_price = 0.0
        self._last_update = 0.0
        self._running = False
        self._ws = None
        self._thread = None
        self._reconnect_delay = 1
        self._max_reconnect_delay = 60
        self._url = "wss://ws.okx.com:8443/ws/v5/public"

    @property
    def latest_price(self) -> float:
        return self._latest_price

    @property
    def is_connected(self) -> bool:
        return self._latest_price > 0 and time.time() - self._last_update < 30

    def start(self):
        if websocket is None:
            self.log.warning("websocket-client 未安装, 使用REST回退")
            return
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        self.log.info(f"WS行情启动: {self._symbol}")

    def stop(self):
        self._running = False
        if self._ws:
            try:
                self._ws.close()
            except:
                pass

    def _run_loop(self):
        while self._running:
            try:
                self._connect()
            except Exception as e:
                self.log.warning(f"WS连接异常: {e}")
            if not self._running:
                break
            time.sleep(self._reconnect_delay)
            self._reconnect_delay = min(self._reconnect_delay * 2, self._max_reconnect_delay)

    def _connect(self):
        ws = websocket.WebSocketApp(
            self._url,
            on_open=self._on_open,
            on_message=self._on_message,
            on_error=self._on_error,
            on_close=self._on_close,
        )
        self._ws = ws
        ws.run_forever(reconnect=0)  # We handle reconnection ourselves

    def _on_open(self, ws):
        self._reconnect_delay = 1
        sub = {
            "op": "subscribe",
            "args": [{"channel": "tickers", "instId": self._symbol}]
        }
        ws.send(json.dumps(sub))
        self.log.info(f"WS已连接: {self._symbol}")

    def _on_message(self, ws, message):
        try:
            data = json.loads(message)
            if "data" in data:
                for tick in data["data"]:
                    last = tick.get("last", "")
                    if last:
                        self._latest_price = float(last)
                        self._last_update = time.time()
        except:
            pass

    def _on_error(self, ws, error):
        self.log.warning(f"WS错误: {error}")

    def _on_close(self, ws, close_status_code, close_msg):
        self.log.info(f"WS断开: code={close_status_code}")


class WSClientManager:
    """管理多个WS连接, 每个交易对一个"""

    def __init__(self):
        self._clients = {}
        self._lock = threading.Lock()

    def subscribe(self, symbol: str) -> WSMarketClient:
        with self._lock:
            if symbol not in self._clients:
                client = WSMarketClient(symbol)
                self._clients[symbol] = client
                client.start()
            return self._clients[symbol]

    def get_price(self, symbol: str) -> float:
        with self._lock:
            client = self._clients.get(symbol)
            if client and client.is_connected:
                return client.latest_price
            return 0.0

    def stop_all(self):
        for client in self._clients.values():
            client.stop()

    @property
    def has_any(self) -> bool:
        return any(c.is_connected for c in self._clients.values())