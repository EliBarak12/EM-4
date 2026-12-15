from datetime import datetime, timedelta, timezone
from math import ceil

TOOLS = ["get_metric_data", "get_metric_metadata", "get_active_alarms", "get_alarm_history"]
NOW = datetime(2025, 1, 15, 9, 30, tzinfo=timezone.utc)
FIRST = NOW - timedelta(minutes=30)
META = {
    "Duration": ("Elapsed time spent running the function code, excluding cold start initialization.", "Average, Maximum", "Milliseconds"),
    "Errors": ("Invocations that ended with an error.", "Sum", "Count"),
    "Invocations": ("Number of times the function code ran.", "Sum", "Count"),
}
# Five-minute rollups: invocations, errors, mean duration in ms.
DATA = {
    ("us-east-1", "digest"): [(75,1,605),(90,0,700),(100,0,1350),(85,1,815),(94,2,840),(99,1,1520)],
    ("us-east-1", "receipt"): [(100,1,230),(120,3,250),(110,2,200),(105,9,250),(115,0,205),(150,6,215)],
    ("eu-west-1", "digest"): [(55,0,450),(47,0,460),(59,0,500),(60,0,580),(68,0,610),(71,0,650)],
}
RULES = {
    ("us-east-1","digest-slow"): ("digest","Duration",1200),
    ("us-east-1","receipt-errors"): ("receipt","Errors",5),
    ("eu-west-1","digest-slow"): ("digest","Duration",1200),
}

def iso(t):
    return t.isoformat().replace("+00:00","Z")

def window(a, delta):
    start, end = a.get("start_time"), a.get("end_time")
    end = datetime.fromisoformat(end.replace("Z","+00:00")) if end else NOW
    start = datetime.fromisoformat(start.replace("Z","+00:00")) if start else end - delta
    if start >= end:
        raise ValueError("Invalid interval")
    return start, end

def changes(region, name):
    function, metric, threshold = RULES[region, name]
    old, events = "OK", []
    for i, (_, errors, duration) in enumerate(DATA[region,function]):
        value = errors if metric=="Errors" else duration
        new = "ALARM" if value > threshold else "OK"
        if old != new:
            events.append(dict(alarm_name=name,alarm_type="MetricAlarm",timestamp=iso(FIRST+timedelta(minutes=5*(i+1))),
                history_item_type="StateUpdate",history_summary=f"{old} to {new}",old_state=old,new_state=new,
                state_reason=f"{metric} {value}, threshold {threshold}"))
            old = new
    return events

def handle(name, args, state):
    if name not in TOOLS or args.get("profile_name"):
        raise ValueError("Unsupported request")
    region = args.get("region") or "us-east-1"
    if name.startswith("get_metric"):
        metric = args.get("metric_name")
        if args.get("namespace")!="AWS/Lambda" or metric not in META:
            raise ValueError("Unsupported metric")
        desc, rec, unit = META[metric]
        if name=="get_metric_metadata":
            return dict(result=dict(description=desc, recommendedStatistics=rec, unit=unit))
        if any(args.get(k) for k in ("queries","schema_dimension_keys","group_by_dimension","limit","sort_order","order_by_statistic")):
            raise ValueError("Only standard metric requests are supported")
        dims=args.get("dimensions",[])
        if len(dims)!=1 or dims[0]["name"]!="FunctionName":
            raise ValueError("Select one FunctionName")
        function = dims[0]["value"]
        rows = DATA.get((region,function),[])
        start,end = window(args,timedelta(hours=3))
        target = args.get("target_datapoints",60)
        if target<1:
            raise ValueError("Invalid target")
        stat=args.get("statistic","AVG")
        if stat not in (("Average","AVG") if metric=="Duration" else ("Sum","SUM")):
            raise ValueError("Available statistic: Average for Duration, Sum for counts")
        points = [(FIRST+timedelta(minutes=i*5),r) for i,r in enumerate(rows) if start<=FIRST+timedelta(minutes=i*5)<end]
        n=max(1,ceil(len(points)/target))
        out=[]
        for i in range(0,len(points),n):
            group=points[i:i+n]
            total=sum(r[0] for _,r in group)
            val={"Duration":sum(r[0]*r[2] for _,r in group)/total, "Invocations":total, "Errors":sum(r[1] for _,r in group)}[metric]
            out.append(dict(timestamp=iso(group[0][0]),value=val))
        return dict(metricDataResults=[dict(id="m1",label=f"{function} {metric} ({unit})",statusCode="Complete",datapoints=out)],
                    messages=[dict(Code="Info",Value=f"Snapshot {iso(NOW)}, data from {iso(FIRST)}, {n*5} minute buckets")])
    limit=args.get("max_items") if args.get("max_items") is not None else 50
    if limit<1:
        raise ValueError("Invalid max_items")
    if name=="get_active_alarms":
        active=[]
        for (reg,alarm),(function,metric,threshold) in RULES.items():
            if reg!=region:
                continue
            history=changes(reg,alarm)
            if history and history[-1]["new_state"]=="ALARM":
                active.append(dict(alarm_name=alarm,state_value="ALARM",state_reason=history[-1]["state_reason"],
                    metric_name=metric,namespace="AWS/Lambda",dimensions=[dict(Name="FunctionName",Value=function)],
                    threshold=threshold,comparison_operator="GreaterThanThreshold",state_updated_timestamp=history[-1]["timestamp"]))
        return dict(metric_alarms=active[:limit],composite_alarms=[],has_more_results=len(active)>limit)
    alarm=args["alarm_name"]
    if (region,alarm) not in RULES or args.get("history_item_type","StateUpdate")!="StateUpdate" or args.get("include_component_alarms"):
        raise ValueError("Unsupported history request")
    start,end=window(args,timedelta(days=1))
    history=changes(region,alarm)
    selected=[item for item in reversed(history) if start<=datetime.fromisoformat(item["timestamp"].replace("Z","+00:00"))<=end]
    details=dict(alarm_name=alarm,alarm_type="MetricAlarm",current_state=history[-1]["new_state"] if history else "OK")
    return dict(result=dict(alarm_details=details,history_items=selected[:limit],has_more_results=len(selected)>limit))
