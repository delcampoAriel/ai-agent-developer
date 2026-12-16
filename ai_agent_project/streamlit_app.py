"""Interfaz Streamlit: cliente HTTP de FastAPI, sin importar módulos del agente."""
from __future__ import annotations
import os
import requests
import streamlit as st

API = os.getenv("C14_API_URL", "http://localhost:8000").rstrip("/")
st.set_page_config(page_title="Clase 14 · Agente de soporte", page_icon="📨", layout="wide")
st.title("Agente de soporte — Clase 14")
st.caption("Dos clientes, un servicio. Dry-run: no se envía ningún email.")


def call_api(method: str, path: str, **kwargs):
    """Único punto de comunicación; no lee archivos JSON ni ejecuta hitl.py."""
    try:
        response = requests.request(method, API + path, timeout=20, **kwargs)
        response.raise_for_status()
        return response.json()
    except requests.RequestException as exc:
        st.error(f"No pudimos completar la operación en {path}: {exc}")
        return None


cases = call_api("GET", "/cases")
if not cases:
    st.stop()
options = {f'{x["subject"]} · {x["thread_id"]}': x["thread_id"] for x in cases}
selected = st.selectbox("Caso sintético", options)
message = st.text_input("Instrucción", "Preparar respuesta con evidencia y pedir aprobación")
if "c14_run_id" not in st.session_state:
    st.session_state.c14_run_id = ""

if st.button("Crear ejecución", type="primary"):
    result = call_api("POST", "/runs", json={
        "thread_id": options[selected], "user_message": message,
    })
    if result:
        st.session_state.c14_run_id = result["run_id"]

run_id = st.text_input("Run ID — también podés pegarlo desde Swagger",
                       value=st.session_state.c14_run_id)
if not run_id:
    st.info("Primero creá una ejecución o pegá un run_id existente.")
    st.stop()
run = call_api("GET", f"/runs/{run_id}")
if not run:
    st.stop()
st.subheader("Ejecución")
st.write("**Estado:**", run["status"])
st.write("**thread_id:**", run["thread_id"])
st.code(run["run_id"], language=None)
action = run.get("pending_action")
if action:
    st.subheader("Propuesta para revisión")
    st.write("**Versión:**", action["version"])
    st.write("**Fuentes:**", action.get("evidence_used") or "Sin evidencia")
    st.text_area("Borrador", action["args"].get("body", ""), height=130, disabled=True)

if run["status"] == "waiting_for_approval" and action:
    with st.form("human_gate"):
        choice = st.radio("Decisión", ["approve", "edit", "reject"], horizontal=True)
        revised = st.text_area("Cuerpo editado (solo si elegís edit)",
                               action["args"].get("body", ""))
        submit = st.form_submit_button("Confirmar decisión")
    if submit:
        data = {"decision": choice, "actor": "alumno-c14",
                "action_id": action["action_id"],
                "proposal_version": action["version"], "args_hash": action["args_hash"]}
        if choice == "edit":
            data["edited_args"] = {"body": revised}
        if call_api("POST", f"/runs/{run_id}/decisions", json=data):
            st.rerun()

if run["status"] == "approved_pending_policy":
    if st.button("Reanudar (dry-run)", type="primary"):
        if call_api("POST", f"/runs/{run_id}/resume"):
            st.rerun()
if run.get("result"):
    st.success("Resultado guardado. No hubo envío real.")
    st.json(run["result"])
with st.expander("Eventos persistidos"):
    st.json(call_api("GET", f"/runs/{run_id}/events") or [])
