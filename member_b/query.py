"""Run a live query against the loaded Hive database."""
import argparse
import json
import os
from common import VERSIONS, catalog
from spark_reader import initialize, spark_reader

if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('edition',choices=VERSIONS)
    p.add_argument('query_id',choices=list(catalog.BY_ID))
    p.add_argument('params',nargs='?',type=json.loads,default={})
    args=p.parse_args()
    os.environ['MOVIES_B_EDITION']=args.edition
    req=dict(version=VERSIONS[args.edition],query_id=args.query_id,params=catalog.validate(args.query_id,args.params))
    reader=initialize()
    try:
        print(json.dumps(spark_reader(req),ensure_ascii=False,indent=2))
    finally:
        reader.spark.stop()
