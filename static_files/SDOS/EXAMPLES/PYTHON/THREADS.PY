# Multithreaded calculations: several threads work at once on integer, float,
# bitwise, comparison and big-number arithmetic, and the results are checked
# against the same work done without threads.
import math
import queue
import random
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

THREADS = 4


def harmonic(first, last):
    total = 0.0
    for n in range(first, last):
        total += 1.0 / n
    return total


def primes(first, last):
    return sum(1 for n in range(max(first, 2), last) if all(n % d for d in range(2, math.isqrt(n) + 1)))


def mixed(first, last):
    value = 1
    for n in range(first, last):
        value = (value * 31 + n ** 3) % 1000003 ^ (n << 2 & 0xFF) | (n >> 3)
        value -= n // 7
        value = -value if value < 0 and not n % 5 else value
    return value


def split(count):
    return [(1 + i * count // THREADS, 1 + (i + 1) * count // THREADS) for i in range(THREADS)]


print("Python", sys.version.split()[0], "on", sys.platform, "-", THREADS, "threads")
bad = 0


def check(name, good):
    global bad
    bad += not good
    print("ok  " if good else "FAIL", name)


# 1. Plain threads with a lock around the shared total.
lock, total, seen = threading.Lock(), 0.0, set()


def worker(first, last):
    global total
    part = harmonic(first, last)
    with lock:
        total += part
        seen.add(threading.get_ident())


threads = [threading.Thread(target=worker, args=part) for part in split(20000)]
for t in threads:
    t.start()
for t in threads:
    t.join()
print("     harmonic sum:", total)
check("float sum from threads", math.isclose(total, harmonic(1, 20001), rel_tol=1e-12))
check("every thread had its own identity", len(seen) == THREADS)

# 2. A pool of workers that return values.
with ThreadPoolExecutor(THREADS) as pool:
    found = sum(pool.map(lambda p: primes(*p), split(5000)))
    values = list(pool.map(lambda p: mixed(*p), split(8000)))
print("     primes below 5001:", found)
check("prime count from a pool", found == 669)
check("mixed operators from a pool", values == [mixed(*p) for p in split(8000)])

# 3. Threads passing work through a queue: Monte Carlo pi.
tasks, results = queue.Queue(), queue.Queue()


def darts():
    while (seed := tasks.get()) is not None:
        r = random.Random(seed)
        results.put(sum(r.random() ** 2 + r.random() ** 2 <= 1.0 for _ in range(4000)))


threads = [threading.Thread(target=darts) for _ in range(THREADS)]
for t in threads:
    t.start()
for seed in range(8):
    tasks.put(seed)
for t in threads:
    tasks.put(None)
for t in threads:
    t.join()
pi = 4 * sum(results.get() for _ in range(8)) / 32000
print("     pi is about", round(pi, 3))
check("pi from a queue", abs(pi - math.pi) < 0.05)

# 4. Events and waiting take real time.
event, start = threading.Event(), time.monotonic()
threading.Timer(0.3, event.set).start()
check("timer thread wakes the main thread", event.wait(10) and 0.25 < time.monotonic() - start < 5)

# 5. A few more operands.
check("floats", 0.1 + 0.2 != 0.3 and math.isclose(0.1 + 0.2, 0.3) and -7.5 // 2 == -4.0 and -7.5 % 2 == 0.5)
check("big integers", 2 ** 100 == 1267650600228229401496703205376 and 2 ** 200 // 2 ** 100 == 2 ** 100)
check("complex numbers", (3 + 4j) * (1 - 2j) == 11 - 2j and abs(3 + 4j) == 5.0)
check("bits", (0b1010 ^ 0b0110, ~5, 1 << 40, -17 >> 2) == (12, -6, 1099511627776, -5))
print("THREAD TEST PASS" if not bad else "THREAD TEST FAILED: %d" % bad)
