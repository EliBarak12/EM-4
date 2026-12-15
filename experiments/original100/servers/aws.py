"""Loopback CloudWatch API, snapshot as of 2025-01-15 09:30 UTC."""
import ast
import json
import operator
import re
from datetime import datetime, timezone

START = int(datetime(2025, 1, 15, 9, tzinfo=timezone.utc).timestamp())
STEP = 300
# Five-minute interval starts. Duration is the invocation-weighted mean in ms.
SAMPLES = {
    'atlas-checkout': {
        'Invocations': [800, 900, 1000, 1200, 1100, 1000],
        'Errors': [2, 9, 34, 48, 21, 16],
        'Duration': [180, 205, 380, 520, 315, 280],
    },
    'atlas-search': {
        'Invocations': [1400, 1600, 1800, 2000, 1700, 1500],
        'Errors': [1, 12, 18, 6, 3, 0],
        'Duration': [95, 165, 220, 130, 105, 90],
    },
}
THRESHOLDS = {'checkout-errors': 15, 'search-errors': 10}


def config(url):
    return dict(TZ='UTC', AWS_ACCESS_KEY_ID='local', AWS_SECRET_ACCESS_KEY='dummy',
                AWS_DEFAULT_REGION='us-east-1', AWS_REGION='us-east-1',
                AWS_EC2_METADATA_DISABLED='true', AWS_ENDPOINT_URL=url,
                AWS_ENDPOINT_URL_CLOUDWATCH=url, AWS_MAX_ATTEMPTS='1',
                NO_PROXY='127.0.0.1,localhost')


def _alarms():
    alarms, history = [], []
    for name, threshold in THRESHOLDS.items():
        fn = 'atlas-' + name.split('-')[0]
        state = 'OK'
        changed = START
        for i, count in enumerate(SAMPLES[fn]['Errors']):
            new = 'ALARM' if count >= threshold else 'OK'
            if new == state:
                continue
            changed = START + (i + 1) * STEP
            relation = 'greater than or equal to' if new == 'ALARM' else 'below'
            reason = f'1 out of 1 datapoints [{count}] was {relation} the threshold ({threshold}).'
            history.append(dict(AlarmName=name, AlarmType='MetricAlarm', Timestamp=changed,
                                HistoryItemType='StateUpdate',
                                HistorySummary=f'Alarm updated from {state} to {new}',
                                HistoryData=json.dumps({
                                    'version': '1.0', 'oldState': {'stateValue': state},
                                    'newState': {'stateValue': new, 'stateReason': reason},
                                })))
            state = new
        alarms.append(dict(AlarmName=name, AlarmDescription=f'Five-minute error count for {fn}',
                           StateValue=state, StateReason=reason, StateUpdatedTimestamp=changed,
                           StateTransitionedTimestamp=changed, Namespace='AWS/Lambda',
                           MetricName='Errors', Statistic='Sum', Period=STEP, Unit='Count',
                           Dimensions=[{'Name': 'FunctionName', 'Value': fn}],
                           Threshold=threshold, ComparisonOperator='GreaterThanOrEqualToThreshold',
                           EvaluationPeriods=1, DatapointsToAlarm=1, TreatMissingData='notBreaching'))
    return alarms, history


def _stat(points, metric, statistic):
    # Each row is a count observation or an average over n duration observations.
    total = sum(v * n for v, n in points)
    count = sum(n for _, n in points)
    stat = statistic.upper()
    if stat in ('AVERAGE', 'AVG'):
        return total / count
    if stat == 'SUM':
        return total
    if stat in ('COUNT', 'SAMPLECOUNT'):
        return count
    if stat in ('MAXIMUM', 'MAX'):
        return max(v for v, _ in points)
    if stat in ('MINIMUM', 'MIN'):
        return min(v for v, _ in points)
    raise ValueError(f'Unsupported statistic for {metric}: {statistic}')


def _aggregate(functions, metric, stat, period, start, end):
    buckets = {}
    for fn in functions:
        data = SAMPLES[fn]
        for i, value in enumerate(data.get(metric, [])):
            t = START + i * STEP
            if start <= t < end:
                bucket = start + ((t - start) // period) * period
                n = data['Invocations'][i] if metric == 'Duration' else 1
                buckets.setdefault(bucket, []).append((value, n))
    return {t: _stat(rows, metric, stat) for t, rows in buckets.items()}


def _metric(query, start, end):
    ms = query.get('MetricStat', {})
    period = int(ms.get('Period', query.get('Period', STEP)))
    if period <= 0:
        raise ValueError('Period must be positive')
    if ms:
        spec = ms['Metric']
        dims = {d['Name']: d['Value'] for d in spec.get('Dimensions', [])}
        functions = [fn for fn in SAMPLES if dims == {'FunctionName': fn} or not dims]
        metric, stat = spec['MetricName'], ms['Stat']
        if spec['Namespace'] != 'AWS/Lambda':
            functions = []
        label = ' '.join(filter(None, [dims.get('FunctionName'), metric]))
        return [(label, _aggregate(functions, metric, stat, period, start, end))]
    sql = query['Expression'].replace('"', '')
    match = re.search(r'(?i)SELECT\s+(\w+)\s*\(\s*(\w+)\s*\)', sql)
    if not match or 'AWS/Lambda' not in sql:
        raise ValueError('Invalid Metrics Insights query')
    stat, metric = match.groups()
    selected = re.search(r"(?i)FunctionName\s*=\s*'?([\w-]+)", sql)
    functions = [fn for fn in SAMPLES if not selected or selected[1] == fn]
    if not re.search(r'(?i)GROUP\s+BY\s+FunctionName', sql):
        return [(metric, _aggregate(functions, metric, stat, period, start, end))]
    rows = [(fn, _aggregate([fn], metric, stat, period, start, end)) for fn in functions]
    sort = re.search(r'(?i)ORDER BY (\w+)\(\)\s*(DESC|ASC)?', sql)
    if sort:
        rows.sort(key=lambda row: _stat([(v, 1) for v in row[1].values()], metric, sort[1])
                  if row[1] else 0, reverse=(sort[2] or 'ASC').upper() == 'DESC')
    limit = re.search(r'(?i)LIMIT\s+(\d+)', sql)
    return rows[:int(limit[1])] if limit else rows


def _expression(expr, series):
    # Arithmetic only. No evaluation of arbitrary input as Python code.
    ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
           ast.Div: operator.truediv}
    tree = ast.parse(expr.strip(), mode='eval')
    if sum(1 for _ in ast.walk(tree)) > 80:
        raise ValueError('Expression too long')
    def calculate(node, t):
        if isinstance(node, ast.Constant) and type(node.value) in (float, int):
            return float(node.value)
        if isinstance(node, ast.Name):
            return series[node.id].get(t, 0)
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            return ops[type(node.op)](calculate(node.left, t), calculate(node.right, t))
        raise ValueError('Unsupported metric math expression')
    result = {}
    for timestamp in set().union(*series.values()):
        try:
            result[timestamp] = calculate(tree.body, timestamp)
        except ZeroDivisionError:
            continue
    return result


def _metrics(body):
    start, end = int(body['StartTime']), int(body['EndTime'])
    queries = body['MetricDataQueries']
    rows, series, result = {}, {}, []
    for q in queries:
        if 'MetricStat' in q or q['Expression'].lstrip().upper().startswith('SELECT'):
            rows[q['Id']] = _metric(q, start, end)
            if len(rows[q['Id']]) == 1:
                series[q['Id']] = rows[q['Id']][0][1]
    for q in queries:
        key = q['Id']
        if key not in rows:
            series[key] = _expression(q['Expression'], series)
            rows[key] = [(q['Expression'], series[key])]
        if not q.get('ReturnData', True):
            continue
        for label, points in rows[key]:
            times = sorted(points, reverse=body.get('ScanBy') != 'TimestampAscending')
            result.append(dict(Id=key, Label=q.get('Label', label), Timestamps=times,
                               Values=[points[t] for t in times], StatusCode='Complete'))
    return {'MetricDataResults': result}


def handle(method, path, q, body, state):
    if method != 'POST' or not isinstance(body, dict):
        return 400, {'__type': 'InvalidAction', 'message': 'Expected CloudWatch JSON request'}
    op = q.get('_target', '').split('.')[-1]
    if 'MetricDataQueries' in body:
        try:
            return _metrics(body)
        except (ValueError, KeyError, SyntaxError, TypeError, OverflowError) as exc:
            return 400, {'__type': 'InvalidParameterValue', 'message': str(exc)}
    alarms, history = _alarms()
    if op == 'DescribeAlarmHistory' or any(k in body for k in ('HistoryItemType','StartDate','EndDate','AlarmName')):
        items = [item for item in history
                 if body.get('StartDate', 0) <= item['Timestamp'] < body.get('EndDate', 2**40)
                 and body.get('AlarmName', item['AlarmName']) == item['AlarmName']
                 and body.get('HistoryItemType', 'StateUpdate') == 'StateUpdate']
        items.sort(key=lambda i: i['Timestamp'], reverse=body.get('ScanBy') != 'TimestampAscending')
        return {'AlarmHistoryItems': items}
    if op == 'DescribeAlarms' or not body or any(k in body for k in ('AlarmTypes','AlarmNames','StateValue','AlarmNamePrefix')):
        return {'CompositeAlarms': [], 'MetricAlarms': [
            alarm for alarm in alarms if alarm['AlarmName'] in body.get('AlarmNames', THRESHOLDS)
            and alarm['AlarmName'].startswith(body.get('AlarmNamePrefix', ''))
            and body.get('StateValue', alarm['StateValue']) == alarm['StateValue']
            and 'MetricAlarm' in body.get('AlarmTypes', ['MetricAlarm'])]}
    return 400, {'__type': 'InvalidAction', 'message': 'Unsupported operation'}
