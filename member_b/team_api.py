"""Run C's existing API factory with one eagerly initialized Spark reader."""
import argparse
from contextlib import asynccontextmanager
import os
import signal
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from common import VERSIONS, check
from spark_reader import initialize, spark_reader


def create_app(edition):
    from member_c.api import create_app as create_team, spark_edition
    check(edition in ('sample','v1','v2','v3'), 'Team service requires a frozen release')
    spark_edition(VERSIONS[edition])
    os.environ['MOVIES_B_EDITION'] = edition
    reader = initialize()
    check(reader.version==VERSIONS[edition], 'Restart the service before changing release')
    try:
        app = create_team(dataset=reader.version, spark_reader=spark_reader)
    except Exception:
        reader.spark.stop()
        raise
    # C now supplies a custom lifespan. Preserve graph cleanup and stop Spark too.
    original_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(app):
        try:
            async with original_lifespan(app) as state:
                yield state
        finally:
            reader.spark.stop()

    app.router.lifespan_context = lifespan
    return app


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('edition',choices=['sample','v1','v2','v3'])
    parser.add_argument('--port',type=int,default=8781)
    args = parser.parse_args()
    import uvicorn
    # Uvicorn replays Ctrl+C after shutdown. Restore the CLI's handler so it
    # cannot call PySpark's cancelAllJobs() on the already stopped context.
    previous = signal.getsignal(signal.SIGINT)
    app = create_app(args.edition)
    signal.signal(signal.SIGINT, previous)
    uvicorn.run(app,host='127.0.0.1',port=args.port,access_log=False)
