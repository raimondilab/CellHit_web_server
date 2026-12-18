"""Write the per-task table file for tasks that finished before the worker wrote it.

New tasks get their SQLite table from the worker. Tasks that are already stored keep
only the table inside the Celery result, so the result page would find nothing once it
reads the table page by page. This writes the missing files from the stored results.

Run it once from the CLRP root, with the same environment as the worker:

    python backfill_table_sqlite.py             # report what is missing
    python backfill_table_sqlite.py --write     # write the missing files

The results are read from the folder that is being scanned, so CELERY_RESULT_BACKEND
does not have to be set in the shell; when it is set, that value wins.

Tasks are read one at a time and released, so memory stays at about one result.
"""

import argparse
import gc
import os
import sys
import time

import pandas as pd

CELERY_RESULTS_DIR = "/var/lib/cellhit/celery_results"
CELERY_PREFIX = "celery-task-meta-"


def load_worker(results_dir):
    """Import the worker with its result backend pointed at `results_dir`.

    worker.py reads CELERY_RESULT_BACKEND when it is imported and otherwise falls back
    to Redis, where these results are not: so the variable is set before the import.
    """
    os.environ.setdefault("CELERY_RESULT_BACKEND", f"file://{results_dir}")
    print(f"result backend: {os.environ['CELERY_RESULT_BACKEND']}")

    from tasks import worker
    return worker


def stored_task_ids(results_dir):
    """Task ids of the results stored by the Celery file backend, oldest first."""
    if not os.path.isdir(results_dir):
        raise SystemExit(f"result folder not found: {results_dir}")

    entries = []
    for name in os.listdir(results_dir):
        if not name.startswith(CELERY_PREFIX):
            continue
        path = os.path.join(results_dir, name)
        if os.path.isfile(path):
            entries.append((os.path.getmtime(path), name[len(CELERY_PREFIX):]))

    return [task_id for _, task_id in sorted(entries)]


def table_rows(worker, task_id):
    """The table of a finished analysis task and its state; the table is None when it has none."""
    task = worker.get_task(task_id)
    state = task.state

    if not task.ready() or state == "FAILURE":
        return None, state
    if not isinstance(task.result, dict):
        return None, state

    return task.result.get("table") or None, state


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true",
                        help="write the missing files; without it, only report")
    parser.add_argument("--results-dir", default=CELERY_RESULTS_DIR,
                        help=f"Celery result folder (default: {CELERY_RESULTS_DIR})")
    parser.add_argument("--task", action="append", default=None,
                        help="only this task id; may be repeated")
    args = parser.parse_args()

    worker = load_worker(args.results_dir)

    task_ids = args.task if args.task else stored_task_ids(args.results_dir)
    print(f"{len(task_ids)} stored task(s)\n")

    written = skipped = failed = 0
    states = {}

    for task_id in task_ids:
        path = worker.table_sqlite_path(task_id)

        if os.path.exists(path):
            print(f"  have   {task_id}")
            skipped += 1
            continue

        try:
            rows, state = table_rows(worker, task_id)
        except Exception as exc:
            print(f"  ERROR  {task_id}: cannot read the result: {exc}")
            failed += 1
            continue

        states[state] = states.get(state, 0) + 1

        if not rows:
            print(f"  none   {task_id}  ({state}: alignment task, failed, still running "
                  f"or unknown to this backend)")
            skipped += 1
            continue

        if not args.write:
            print(f"  TODO   {task_id}  ({len(rows)} rows)")
            written += 1
            del rows
            gc.collect()
            continue

        start = time.time()
        try:
            worker.save_table_sqlite(task_id, pd.DataFrame(rows))
        except Exception as exc:
            print(f"  ERROR  {task_id}: cannot write the table: {exc}")
            failed += 1
            continue
        finally:
            del rows
            gc.collect()

        if os.path.exists(path):
            print(f"  wrote  {task_id}  ({time.time() - start:.1f} s)")
            written += 1
        else:
            print(f"  ERROR  {task_id}: no file after writing")
            failed += 1

    verb = "written" if args.write else "to write"
    print(f"\n{written} {verb}, {skipped} skipped, {failed} failed")

    if states:
        print("task states: " + ", ".join(f"{state} {count}"
                                          for state, count in sorted(states.items())))
    if states.get("PENDING") == sum(states.values()):
        print("\nEvery task is PENDING, which means this backend does not know any of them.\n"
              "Check that --results-dir is the folder the worker writes to, or set\n"
              "CELERY_RESULT_BACKEND to the value the running API uses:\n"
              "  tr '\\0' '\\n' < /proc/$(pgrep -f 'uvicorn api:app' | head -1)/environ | grep CELERY")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())