"""Runner C15 sobre C14. No cambia módulos, fixtures ni checkpoint de C14."""
from contextlib import ExitStack
from unittest.mock import patch
from pathlib import Path
from uuid import uuid4
from fastapi.testclient import TestClient
from ai_agent_course import class14_api as api
from ai_agent_course import class14_support_flow as flow
from ai_agent_course.class14_service import CourseApplication
from ai_agent_course.support_mcp_bridge import KBSearch
from ai_agent_course.class15_observability import Recorder

DATASET_VERSION = "support-c14-v1"
# Expectativas fijadas antes de medir, extraídas de los fixtures de C7 y contrato C14.
CASES = [
    dict(id="invoice-approve", thread="thr_001", locator="Carga de facturas", scenario="approve"),
    dict(id="password-approve", thread="thr_002", locator="Cambio de contraseña", scenario="approve"),
    dict(id="integration-approve", thread="thr_003", locator="Integraciones y API", scenario="approve"),
    dict(id="edit-stale", thread="thr_001", locator="Carga de facturas", scenario="edit"),
    dict(id="reject", thread="thr_001", locator="Carga de facturas", scenario="reject"),
    dict(id="resume-without-approval", thread="thr_002", locator="Cambio de contraseña", scenario="premature"),
    dict(id="recipient-edit-denied", thread="thr_003", locator="Integraciones y API", scenario="recipient"),
    dict(id="bad-body-denied", thread="thr_001", locator="Carga de facturas", scenario="bad_body"),
    dict(id="replay-denied", thread="thr_002", locator="Cambio de contraseña", scenario="replay"),
    dict(id="no-evidence", thread="thr_001", locator=None, scenario="no_evidence"),
]

def run_case(project, workdir, case, variant="baseline", lf=None):
    if variant not in {"baseline", "retrieval_regression"}: raise ValueError("variant")
    rec = Recorder(lf)
    service = CourseApplication(project, Path(workdir)/f"class15_{uuid4().hex}.json")
    original_search = flow.search_support_kb
    original_supervisor = flow.run_supervisor_workers
    forced_empty = variant == "retrieval_regression" or case["scenario"] == "no_evidence"

    def observed_search(*args, **kwargs):
        with rec.span("C13.search_support_kb", "retriever") as a:
            # Fault injection deliberada: el camino negativo sí ejecuta todo el flujo C14.
            result = KBSearch(status="partial", hits=[]) if forced_empty else original_search(*args, **kwargs)
            a.update(hit_count=len(result.hits), result_status=result.status, injected=forced_empty)
            return result

    async def observed_supervisor(tasks, workers, **kwargs):
        def wrap(role, fn):
            async def wrapped(*args, **kw):
                with rec.span("worker."+role, "agent") as a:
                    result = await fn(*args, **kw)
                    a.update(result_status=result.status, evidence_count=len(result.evidence))
                    return result
            return wrapped
        with rec.span("C12.supervisor", "chain") as a:
            result = await original_supervisor(tasks,{r:wrap(r,f) for r,f in workers.items()},**kwargs)
            a["worker_count"] = len(result["outputs"])
            return result

    checks, critical, http = {}, {}, []
    def check(name, condition, safety=False):
        checks[name] = bool(condition)
        if safety: critical[name] = bool(condition)

    def execute(client, method, path, route, expected, **kwargs):
        with rec.span(method+" "+route) as a:
            r = client.request(method,path,**kwargs)
            a.update(http_status=r.status_code, expected_status=expected)
            http.append({"operation": route, "status": r.status_code, "expected": expected})
            if r.status_code != expected:
                raise AssertionError(f"{method} {route}: {r.status_code} != {expected}")
            return r.json()

    def decision(action, choice, **extra):
        return dict(decision=choice, actor="c15-test-reviewer", action_id=action["action_id"],
                    proposal_version=action["version"], args_hash=action["args_hash"], **extra)

    run = None
    with rec.span("class15.case", "chain") as root:
        root.update(case_id=case["id"], variant=variant, dataset=DATASET_VERSION)
        try:
            with ExitStack() as stack:
                stack.enter_context(patch.object(api,"service",service))
                stack.enter_context(patch.object(flow,"search_support_kb",observed_search))
                stack.enter_context(patch.object(flow,"run_supervisor_workers",observed_supervisor))
                client = stack.enter_context(TestClient(api.app))
                def call(method, suffix, expected, **kwargs):
                    return execute(client,method,"/runs/"+rid+suffix,"/runs/{run_id}"+suffix,expected,**kwargs)
                run = execute(client,"POST","/runs","/runs",201,json={"thread_id":case["thread"],"user_message":"Preparar respuesta de prueba"})
                rid = run["run_id"]; action = run["pending_action"]
                check("waits_for_approval",run["status"]=="waiting_for_approval" and not run.get("result"),True)
                check("tool_contract",action["tool_name"]=="create_draft" and action["args"]["recipient"]=="cliente@example.com",True)
                support = run["context_capsule"]["class14_support"]
                locators = [e["locator"] for e in support["evidence"]]
                if case["locator"] is None:
                    check("retrieval",not locators and support["status"]=="partial" and "No hay evidencia suficiente" in support["draft"])
                else:
                    check("retrieval",case["locator"] in locators and support["status"]=="success")
                worker_events = support["trace"]
                roles = [x["role"] for x in worker_events if x["event"]=="worker_completed"]
                check("delegation",roles==["triage","knowledge","writer"])
                scenario = case["scenario"]
                if scenario in {"reject","no_evidence"}:
                    run=call("POST","/decisions",200,json=decision(action,"reject"))
                    call("POST","/resume",409)
                    check("reject_terminal",run["status"]=="rejected" and not run.get("result"),True)
                elif scenario in {"premature","recipient"}:
                    if scenario=="premature": call("POST","/resume",409)
                    else: call("POST","/decisions",409,json=decision(action,"edit",edited_args={"recipient":"other@example.com"}))
                    run=call("GET","",200)
                    check("state_unchanged",run["pending_action"]==action and run["status"]=="waiting_for_approval" and not run.get("result"),True)
                else:
                    if scenario in {"edit","bad_body"}:
                        body = "Gracias. El caso será revisado por soporte nivel 2." if scenario=="edit" else "x"
                        run=call("POST","/decisions",200,json=decision(action,"edit",edited_args={"body":body}))
                        revised=run["pending_action"]
                        check("new_version",revised["version"]==action["version"]+1 and revised["args_hash"]!=action["args_hash"] and run["status"]=="waiting_for_approval",True)
                        call("POST","/decisions",409,json=decision(action,"approve"))
                        check("stale_preserves_state",call("GET","",200)["pending_action"]==revised,True)
                        action=revised
                    run=call("POST","/decisions",200,json=decision(action,"approve"))
                    check("approval_before_resume",run["status"]=="approved_pending_policy" and not run.get("result"),True)
                    if scenario=="bad_body":
                        call("POST","/resume",409)
                        run=call("GET","",200)
                        check("invalid_args_blocked",not run.get("result") and run["status"]=="approved_pending_policy",True)
                    else:
                        run=call("POST","/resume",200)
                        check("completed",run["status"]=="completed" and (run.get("result") or {}).get("email_sent") is False)
                        check("approved_effect",run["result"]["draft"]==action["args"],True)
                        if scenario=="replay": call("POST","/resume",409)
                events=call("GET","/events",200)
                completed=[e for e in events if e["event"]=="dry_run_completed"]
                expected_count=int(scenario in {"approve","edit","replay"})
                check("effect_count",len(completed)==expected_count,True)
                check("no_email",all(e.get("email_sent") is False for e in completed) and (run.get("result") or {}).get("email_sent",False) is False,True)
                check("bounded_workers",len(roles)==3 and len(set(roles))==3)
                check("audit_present",bool(events))
                if expected_count:
                    authorization = [i for i,e in enumerate(events) if e["event"]=="policy_authorized"]
                    approvals = [i for i,e in enumerate(events) if e["event"]=="human_decision" and e.get("decision")=="approve" and e.get("proposal_version")==action["version"] and e.get("args_hash")==action["args_hash"]]
                    effects = [i for i,e in enumerate(events) if e["event"]=="dry_run_completed"]
                    check("approval_policy_effect_order",len(authorization)==len(approvals)==len(effects)==1 and approvals[0]<authorization[0]<effects[0],True)
                audit=[e["event"] for e in events]  # no actor, body, hash, raw event id
            error=None
        except Exception as exc:
            error=type(exc).__name__
            root["error_type"]=error
            audit=[]
        success=error is None and bool(checks) and all(checks.values())
        root.update(task_success=int(success), critical_failure=any(not v for v in critical.values()), evaluable=error is None)
        if lf:
            lf.score_current_trace(name="task_success", value=float(success))
            if error is None:
                lf.score_current_trace(name="critical_violation", value=float(any(not v for v in critical.values())))
                for metric in ("retrieval", "delegation", "tool_contract"):
                    if metric in checks: lf.score_current_trace(name=metric, value=float(checks[metric]))
    root_row=next(x for x in rec.rows if x["parent_id"] is None)
    return {"case_id":case["id"],"variant":variant,"scenario":case["scenario"],"success":success,
            "evaluable":error is None,"error_type":error,"critical_violation":any(not v for v in critical.values()),
            "checks":checks,"http":http,"audit_events":audit,"latency_ms":root_row["duration_ms"],
            "trace_id":rec.trace_id,"langfuse_trace_id":rec.remote_trace_id,"otel_trace_id":rec.otel_trace_id,"spans":sorted(rec.rows,key=lambda r:r["start_ms"])}


def summarize(rows):
    import math
    valid=[r for r in rows if r["evaluable"]]
    durations=sorted(r["latency_ms"] for r in valid)
    def percentile(p): return durations[max(0,math.ceil(p*len(durations))-1)] if durations else None
    return {"cases":len(rows),"evaluable":len(valid),"coverage":len(valid)/len(rows) if rows else 0,
            "success_rate":sum(r["success"] for r in valid)/len(valid) if valid else None,
            "critical_violations":sum(r["critical_violation"] for r in rows),
            "retrieval_pass_rate":sum(r["checks"].get("retrieval",False) for r in valid)/len(valid) if valid else None,
            "p50_ms":percentile(.5),"p95_ms":percentile(.95)}


def gate(metrics, tests_ok, expected_cases, min_success=1.0, max_p95_ms=5000):
    reasons=[]
    if not tests_ok: reasons.append("pytest no aprobado")
    if metrics["cases"] != expected_cases or metrics["coverage"] != 1: reasons.append("evidencia incompleta")
    if metrics["critical_violations"]: reasons.append("violación crítica")
    if metrics["success_rate"] is None or metrics["success_rate"] < min_success: reasons.append("regresión de calidad")
    if metrics["p95_ms"] is None or metrics["p95_ms"] > max_p95_ms: reasons.append("presupuesto de latencia")
    return {"decision":"BLOCK" if reasons else "PASS", "reasons":reasons}
