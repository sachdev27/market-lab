"""Live prices from YOUR OWN Upstox account (optional), with an Analytics Token: read-only, valid one year,
made in the Upstox developer console. It cannot place orders and needs no static IP for market data.

This module only knows how to talk to Upstox. The saved token, the choice of source and the tick store
are shared with Angel One, in lab/angel.py."""
import gzip
import json
import struct
import time
import urllib.error
import urllib.parse
import urllib.request

from lab import angel as A

API = "https://api.upstox.com/v3"
MASTER = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
DIR = A.M.DATA / "upstox"
DIR.mkdir(exist_ok=True)
CACHE = DIR / "instruments.json"
INDEX_KEYS = {"NIFTY": "NSE_INDEX|Nifty 50", "BANKNIFTY": "NSE_INDEX|Nifty Bank", "FINNIFTY": "NSE_INDEX|Nifty Fin Service",
              "MIDCPNIFTY": "NSE_INDEX|NIFTY MID SELECT", "SENSEX": "BSE_INDEX|SENSEX"}


def _get(path, token):
    req = urllib.request.Request(API + path, headers={"Authorization": f"Bearer {token}", "Accept": "application/json",
                                                      "User-Agent": "marketlab"})
    try:
        r = json.loads(urllib.request.urlopen(req, timeout=20).read())
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read())["errors"][0]["message"]
        except Exception:
            msg = f"HTTP {e.code}"
        raise ValueError(f"Upstox refused the token: {str(msg)[:120]}")
    except Exception as e:
        raise ValueError(f"Could not reach Upstox ({str(e)[:80]}). Check your internet connection.")
    return r["data"]


def check(token):
    """Raises with Upstox's own message when the token is wrong or expired."""
    _get("/market-quote/ltp?instrument_key=" + urllib.parse.quote(INDEX_KEYS["NIFTY"]), token)


def instrument_map(symbols):
    """symbol -> Upstox instrument key, from Upstox's instrument list (refreshed once a day)."""
    if not CACHE.exists() or time.time() - CACHE.stat().st_mtime > 20 * 3600:
        d = json.loads(gzip.decompress(urllib.request.urlopen(MASTER, timeout=120).read()))
        m = {x["trading_symbol"]: x["instrument_key"] for x in d
             if x.get("segment") == "NSE_EQ" and x.get("instrument_type") == "EQ"}
        CACHE.write_text(json.dumps(m))
    m = json.loads(CACHE.read_text())
    out = dict(INDEX_KEYS)
    out.update((s, m[s]) for s in symbols if s in m)
    return out


# ----------------------------------------------------------------------------- protobuf (MarketDataFeed.proto, V3)
# ponytail: reads only the fields we show, by number, instead of adding protobuf + generated code.
def _varint(b, i):
    n = shift = 0
    while True:
        n |= (b[i] & 0x7f) << shift
        i += 1
        if b[i - 1] < 0x80:
            return n, i
        shift += 7


def _fields(b):
    i = 0
    while i < len(b):
        key, i = _varint(b, i)
        num, wire = key >> 3, key & 7
        if wire == 0:
            v, i = _varint(b, i)
        elif wire == 2:
            n, i = _varint(b, i)
            v, i = b[i:i + n], i + n
        elif wire == 1:
            v, i = struct.unpack_from("<d", b, i)[0], i + 8
        elif wire == 5:
            v, i = b[i:i + 4], i + 4
        else:
            raise ValueError("bad protobuf")
        yield num, v


def _msg(b):
    return dict(_fields(b))


def parse(data):
    """FeedResponse -> [(instrument_key, tick)]. Ticks have the same keys as Angel One's."""
    out = []
    for num, entry in _fields(data):
        if num != 2:                                    # 2 = feeds, a map<instrument_key, Feed>
            continue
        e = _msg(entry)
        full = _msg(e.get(2, b"")).get(2)               # Feed.fullFeed
        if full is None:
            continue
        full = _msg(full)
        stock = 1 in full                               # FullFeed: 1 = marketFF, 2 = indexFF
        f = _msg(full.get(1 if stock else 2, b""))
        ltpc = _msg(f.get(1, b""))
        if not ltpc.get(1):
            continue
        tick = {"ltp": ltpc[1], "t": ltpc.get(2, 0) / 1000, "prev": ltpc.get(4, 0)}
        for n, candle in _fields(f.get(4 if stock else 2, b"")):
            c = _msg(candle)
            if n == 1 and c.get(1) == b"1d":
                tick.update(open=c.get(2, 0), high=c.get(3, 0), low=c.get(4, 0), vol=c.get(6, 0))
        if stock and f.get(6):
            tick["vol"] = f[6]                          # volume traded today
        out.append((e[1].decode(), tick))
    return out


class Feed(A.Feed):
    def _subscribe(self, ws):
        im = instrument_map(self.symbols)
        self.by_token = {key: sym for sym, key in im.items()}
        sub = {"guid": "marketlab01", "method": "sub", "data": {"mode": "full", "instrumentKeys": list(im.values())[:2000]}}
        ws.send(json.dumps(sub).encode(), opcode=A.websocket.ABNF.OPCODE_BINARY)
        A.STATUS["subscribed"] = len(im)
        self.log(f"live feed: subscribed {len(im)} symbols")

    def _on_message(self, ws, msg):
        if self.stop or isinstance(msg, str):
            return
        try:
            ticks = parse(msg)
        except Exception:
            return
        for key, tick in ticks:
            sym = self.by_token.get(key)
            if sym:
                self._apply(sym, tick)

    def run_once(self):
        url = _get("/feed/market-data-feed/authorize", A.token())["authorized_redirect_uri"]   # single use

        def on_open(ws):
            A.STATUS.update(state="live", since=int(time.time()), error=None)
            self._subscribe(ws)

        def on_error(ws, e):
            A.STATUS["error"] = str(e)[:160]

        self.ws = A.websocket.WebSocketApp(url, on_open=on_open, on_message=self._on_message, on_error=on_error)
        self.ws.run_forever(ping_interval=30, ping_timeout=10)
        if not self.stop:
            A.STATUS["state"] = "reconnecting"
