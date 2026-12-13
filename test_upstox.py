"""python test_upstox.py : the Upstox feed decoder against hand-built protobuf messages."""
import struct

from lab import angel as A
from lab import upstox as U


def vi(n):
    out = bytearray()
    while n >= 0x80:
        out.append(n & 0x7f | 0x80)
        n >>= 7
    return bytes(out + bytes([n]))


def f(num, v):
    if isinstance(v, float):
        return vi(num << 3 | 1) + struct.pack("<d", v)
    if isinstance(v, int):
        return vi(num << 3) + vi(v)
    return vi(num << 3 | 2) + vi(len(v)) + v


ltpc = f(1, 101.5) + f(2, 1_700_000_000_000) + f(4, 99.0)
day = f(1, b"1d") + f(2, 100.0) + f(3, 102.0) + f(4, 98.5) + f(6, 5000)
minute = f(1, b"I1") + f(2, 1.0)
ohlc = f(1, minute) + f(1, day)
stock = f(2, f(2, f(1, f(1, ltpc) + f(4, ohlc) + f(6, 6000))))   # Feed.fullFeed.marketFF
index = f(2, f(2, f(2, f(1, ltpc) + f(2, ohlc))))                # Feed.fullFeed.indexFF
msg = f(1, 1) + f(2, f(1, b"NSE_EQ|X") + stock) + f(2, f(1, b"NSE_INDEX|Nifty 50") + index)

(k1, a), (k2, b) = U.parse(msg)
assert (k1, k2) == ("NSE_EQ|X", "NSE_INDEX|Nifty 50")
assert a == {"ltp": 101.5, "t": 1_700_000_000.0, "prev": 99.0, "open": 100.0, "high": 102.0, "low": 98.5, "vol": 6000}
assert b["ltp"] == 101.5 and b["open"] == 100.0 and b["vol"] == 5000
assert U.parse(f(1, 2)) == []                                    # market_info message: no prices


# reconnect delay: grows while the connection keeps dropping, resets after one that held
waits, clock = [], [0.0]
held = [1, 1, 1, 600, 1]                                         # seconds each connection lasted


class Stop(BaseException):
    pass


class Drops(A.Feed):
    def run_once(self):
        clock[0] += held[len(waits)]


class Wake:
    def wait(self, seconds):
        waits.append(seconds)
        if len(waits) == len(held):
            raise Stop


A.Feed, A._WAKE, A.websocket = Drops, Wake(), True
A.enabled, A.mode, A.time.time = lambda: True, lambda: "angel", lambda: clock[0]
try:
    A.run(lambda: [])
except Stop:
    pass
assert waits == [2, 4, 8, 2, 4], waits
print("ok")
