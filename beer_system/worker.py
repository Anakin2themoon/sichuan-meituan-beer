"""Single-job runner; scheduled from Windows Task Scheduler or run manually."""
import json
from .settings import ROOT
from .store import claim_next_job, connect, ingest_products, now
from .probe import capture_live

def run_once():
    job=claim_next_job()
    if not job:return {"message":"no queued jobs"}
    status="done";error=None; result=None
    try:
        if job["job_type"]=="IMPORT_FIXTURE":
            payload=json.loads((ROOT/"fixtures"/"source_baijiu_chengdu.json").read_text(encoding="utf-8"))
            result=ingest_products(payload, origin="fixture")
        elif job["job_type"]=="UI_PROBE":
            result=capture_live(job["channel"] or "flash")
            if result["blocked"]:
                status="blocked";error=result["reason"]
        else:
            status="blocked";error="真实界面未验证；不执行未经证实的自动浏览流程"
    except Exception as ex:
        status="blocked";error=f"{type(ex).__name__}: {str(ex)[:250]}"
    with connect() as c:
        c.execute("UPDATE jobs SET status=?,updated_at=?,error=? WHERE id=?",(status,now(),error,job["id"]))
    return {"job_id":job["id"],"status":status,"error":error,"result":result}
