"""Reserve fresh Jan-Mar data for execution-only estimation."""

from concurrent.futures import ThreadPoolExecutor

from archive import ASSETS
from market import history

END_Q1 = 1775001600


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        jobs = [
            pool.submit(history, prefix + s, 90, END_Q1)
            for s in ASSETS
            for prefix in ("", "MARK:", "OI:")
        ]
        for job in jobs:
            print(len(job.result()), flush=True)
