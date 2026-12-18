"""Write the per-task table file for tasks that finished before the worker wrote it.

New tasks get their SQLite table from the worker. Tasks that are already stored keep
only the table inside the Celery result, so the result page would find nothing once it
reads the table page by page. This writes the missing files from the stored results.

Run it once from the CLRP root, with the same environment as the worker:

    python backfill_table_sqlite.py             # report what is missing
    python backfill_table_sqlite.py --write     # write the missing files

Tasks are read one at a time and released, so memory stays at about one result.
"""

import argparse
import gc
import os
import sys
import time

import pandas as pd

from tasks import worker

CELERY_RESULTS_DIR = "/var/lib/cellhit/celery_results"
CELERY_PREFIX = "celery-task-meta-"


def stored_task_ids(results_dir):
    """Task ids of the results stored by the Celery file backend, newest last."""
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


def table_rows(task_id):
    """The table of a finished analysis task, or None when it has none."""
    task = worker.get_task(task_id)

    if not task.ready() or task.state == "FAILURE":
        return None
    if not isinstance(task.result, dict):
        return None

    return task.result.get("table") or None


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

    task_ids = args.task if args.task else stored_task_ids(args.results_dir)
    print(f"{len(task_ids)} stored task(s)\n")

    written = skipped = failed = 0

    for task_id in task_ids:
        path = worker.table_sqlite_path(task_id)

        if os.path.exists(path):
            print(f"  have   {task_id}")
            skipped += 1
            continue

        try:
            rows = table_rows(task_id)
        except Exception as exc:
            print(f"  ERROR  {task_id}: cannot read the result: {exc}")
            failed += 1
            continue

        if not rows:
            print(f"  none   {task_id}  (no table: alignment task, failed or still running)")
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
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
