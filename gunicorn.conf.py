"""Gunicorn settings (3.101.0). start.sh gives the port, workers and threads.

The app is loaded ONCE, in the parent process, and the workers are forked
from it: one database migration, one set of start-up messages, a faster
restart, and one shared copy of the code in memory. Anything that must be a
worker's own (threads, scheduler, identity) starts in app.start_runtime(),
after the fork. THEATER_PRELOAD=0 in .env goes back to one load per worker.
"""
import gc
import os

preload_app = os.environ.get('THEATER_PRELOAD', '1') != '0'
if preload_app:
    os.environ['THEATER_PRELOADED'] = '1'   # read by app.py: don't start threads at import


def when_ready(server):
    if preload_app:
        # Keep the loaded code out of the garbage collector's reach, so a
        # worker's collection doesn't copy the shared pages.
        gc.collect()
        gc.freeze()


def post_worker_init(worker):
    # Not post_fork: the worker has its own signal handlers only from here, and
    # a stop during the start-up would be lost.
    if preload_app:
        import app
        app.start_runtime(replacement=worker.age > worker.cfg.workers)
