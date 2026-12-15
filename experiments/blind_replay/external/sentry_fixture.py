"""Run the archived reference server against a closed HTTPX fixture transport."""
import httpx
from mcp_server_sentry import server

ISSUES = {
    "7041": ("Invoice export timed out", "unresolved", "error", 46, "TimeoutError", "export.py", "write_invoice", 81),
    "7042": ("Receipt renderer unavailable", "resolved", "warning", 8, "RenderError", "receipt.py", "render", 49),
    "7043": ("Invoice export timed out", "unresolved", "error", 12, "TimeoutError", "export.py", "write_invoice", 81)
}


def reply(request):
    parts=request.url.path.rstrip("/").split("/")
    if request.method != "GET" or parts[:4]!=["","api","0","issues"] or parts[4] not in ISSUES:
        return httpx.Response(404)
    title,status,level,count,kind,file,fn,line=ISSUES[parts[4]]
    if len(parts)==5:
        return httpx.Response(200,json=dict(title=title,status=status,level=level,count=str(count),
            firstSeen="2026-11-04T12:00:00Z",lastSeen="2026-11-07T08:20:00Z"))
    if parts[5:]!=["hashes"]:
        return httpx.Response(404)
    frame=dict(filename=file,function=fn,lineNo=line)
    val=dict(type=kind,value=title,stacktrace=dict(frames=[frame]))
    return httpx.Response(200,json=[{"latestEvent":{"entries":[{"type":"exception","data":{"values":[val]}}]}}])


if __name__=="__main__":
    client=httpx.AsyncClient
    httpx.AsyncClient=lambda **kw: client(**kw,transport=httpx.MockTransport(reply),trust_env=False)
    server.main(["--auth-token","fictional-local-fixture"])
