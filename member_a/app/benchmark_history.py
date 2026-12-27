"""Read benchmark files independently. Never infer a shared run from query parameters."""
import json
import logging
import math

from catalog import validate

LOG = logging.getLogger(__name__)
TARGETS = ('opengauss', 'spark', 'neo4j')


def _label(file, row, key, fallback):
    if key in row and key in file and row[key] != file[key]:
        raise ValueError(f'记录与文件的 {key} 不一致')
    if key not in row and key not in file:
        return fallback
    value = row.get(key, file.get(key))
    if (not isinstance(value, str) or not value or len(value) > 160
            or value.strip() != value or not value.isprintable()):
        raise ValueError(f'{key} 格式无效')
    return value


def _record(file, row, source, local_engine):
    if not isinstance(row, dict) or row.get('version', file['version']) != file['version']:
        raise ValueError('记录格式或版本不符')
    engines = TARGETS if source == 'exchange' else (local_engine,)
    if row['engine'] not in engines:
        raise ValueError('引擎与来源不符')
    if type(row['runs']) is not int or row['runs'] < 1:
        raise ValueError('runs 必须为正整数')
    for key in ('median_ms', 'mean_ms'):
        value = row[key]
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError(f'{key} 必须为非负有限数')
    params = validate(row['query_id'], row['params'])
    run_id = _label(file, row, 'run_id', None)
    # Local files written before run IDs were introduced used mode for the phase.
    phase = _label(file, row, 'phase', None) or _label(file, row, 'mode', 'unspecified')
    record = dict(version=file['version'], source=source, run_id=run_id, phase=phase,
                  query_id=row['query_id'], engine=row['engine'], params=params,
                  median_ms=row['median_ms'], mean_ms=row['mean_ms'], runs=row['runs'])
    # Escape sequences in a JSON document can decode to invalid Unicode.
    json.dumps(record, ensure_ascii=False, allow_nan=False).encode('utf-8')
    return record


def read_benchmarks(root, engine, edition, version):
    records = []
    rejected = file_errors = 0
    exchange = root/'exchange'/edition if edition in ('v2','v3') else root/'exchange'
    paths = [('exchange', exchange/'benchmarks.json'),
             ('local', root/'results'/engine/edition/'benchmarks.json')]
    for source, path in paths:
        try:
            file = json.loads(path.read_text(encoding='utf-8-sig'))
            if (not isinstance(file, dict) or not isinstance(file.get('records'), list)
                    or not isinstance(file.get('version'), str)):
                raise ValueError('缺少 version 或 records')
        except FileNotFoundError:
            continue
        except (OSError, ValueError, RecursionError) as exc:
            file_errors += 1
            LOG.warning('无法读取基准文件 %s (%s)', path, type(exc).__name__)
            continue
        if file['version'] != version:
            continue
        unique = {}
        for n, row in enumerate(file['records'], 1):
            try:
                item = _record(file, row, source, engine)
                key = (item['run_id'], item['phase'], item['query_id'],
                       tuple(sorted(item['params'].items())), item['engine'])
                if key in unique:
                    # Multiple values for the same engine in one run are ambiguous.
                    previous, first = unique[key]
                    if previous is not None:
                        unique[key] = (None, first)
                        rejected += 1
                        LOG.warning('基准记录重复 %s 第 %d 条', path, first)
                    raise ValueError('同一轮、阶段、参数及引擎重复')
                unique[key] = (item, n)
            except (KeyError, TypeError, ValueError, OverflowError) as exc:
                rejected += 1
                LOG.warning('基准记录无效 %s 第 %d 条 (%s)', path, n, exc)
        records.extend(item for item, _ in unique.values() if item is not None)
    return dict(version=version, records=records, rejected=rejected, file_errors=file_errors)
