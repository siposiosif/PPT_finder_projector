"""Time the actual local Flask route including serialization and client JSON parsing."""
import argparse
import ctypes
import json
from pathlib import Path
import statistics
import sys
from time import perf_counter


QUERIES = ("isus", "doamne", "domnul este", "isus iubirea mea", "mare este",
           "canta", "isuss", "dragostea", "124", "in", "din cer", "anii trec ca norii")


def memory_mib():
    if sys.platform == "win32":
        counters = (ctypes.c_size_t * 12)()
        if ctypes.windll.psapi.GetProcessMemoryInfo(
            ctypes.c_void_p(-1), ctypes.byref(counters), ctypes.sizeof(counters)
        ):
            return round(counters[2] / (1024 ** 2), 2)


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-dir", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--save-results", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.app_dir.resolve()))
    from app import create_app
    from app.routes import indexer

    before = memory_mib()
    start = perf_counter()
    app = create_app()
    print(f"{len(indexer.index_data)} decks, load {(perf_counter()-start)*1000:.1f} ms, "
          f"working set before/after {before}/{memory_mib()} MiB")
    client = app.test_client()
    client.get("/api/health")
    output = {}
    first, repeat = [], []
    print("Query                     Results   First ms   Repeat ms (median of 3)")
    for query in QUERIES:
        times = []
        for _ in range(4):
            start = perf_counter()
            response = client.get("/api/search", query_string={"q": query})
            data = response.get_json()
            times.append((perf_counter() - start) * 1000)
            assert response.status_code == 200 and output.setdefault(query, data) == data
        first.append(times[0])
        repeat.append(statistics.median(times[1:]))
        print(f"{query:26s} {len(data['results']):6} {first[-1]:10.3f} {repeat[-1]:11.3f}", flush=True)
    print(f"Median across queries (ms)         {statistics.median(first):9.3f} {statistics.median(repeat):11.3f}")
    print(f"Working set after searches {memory_mib()} MiB")
    if args.save_results:
        args.save_results.write_text(json.dumps(output, sort_keys=True, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    run()
