"""ElasticLLM local research console for service, requests, experiments, and resources."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path

import httpx
import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
from app.config import Settings  # noqa: E402

settings = Settings.load(PROJECT_ROOT / "config" / "settings.yaml")
DATABASE_PATH = Path(settings.database_path)
if not DATABASE_PATH.is_absolute():
    DATABASE_PATH = PROJECT_ROOT / DATABASE_PATH
API_ROOT = os.environ.get("ELASTICLLM_API_URL", "http://127.0.0.1:8000").rstrip("/")

st.set_page_config(
    page_title="ElasticLLM · Research Console",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    :root {
      --ink: #e8eef7; --muted: #91a2b8; --panel: #111c2c;
      --panel-soft: #162337; --line: rgba(155,177,207,.14);
      --mint: #66e3bb; --blue: #83aaff; --amber: #f3be69; --red: #ff7b83;
    }
    .stApp { background: radial-gradient(ellipse at 8% 0%, #182b43 0%, #0b1320 48%); }
    [data-testid="stHeader"] { background: transparent; }
    .block-container { max-width: 1500px; padding-top: 1.7rem; padding-bottom: 3rem; }
    [data-testid="stSidebar"] { background: #0d1725; border-right: 1px solid var(--line); }
    [data-testid="stMetric"] { background: linear-gradient(145deg, #16263a, #111c2c); border: 1px solid var(--line); padding: 1rem 1.15rem; border-radius: 14px; }
    [data-testid="stMetricLabel"] { color: var(--muted); }
    [data-testid="stMetricValue"] { color: var(--ink); }
    [data-testid="stMetricValue"] [data-testid="stMarkdownContainer"] p { font-size:1.42rem !important; line-height:1.25; white-space:normal; overflow:visible; text-overflow:clip; }
    [data-testid="stMetricValue"] .stMarkdownEllipsis { overflow:visible; white-space:normal; text-overflow:clip; }
    [data-testid="stTabs"] button { font-weight: 600; }
    [data-testid="stTabs"] button[aria-selected="true"] { color: var(--mint); border-bottom-color: var(--mint); }
    [data-testid="stDataFrame"] { border: 1px solid var(--line); border-radius: 12px; overflow: hidden; }
    div[data-testid="stForm"] { background: rgba(17,28,44,.8); border: 1px solid var(--line); padding: 1rem; border-radius: 14px; }
    .hero { display:flex; align-items:center; gap:16px; margin: 0 0 1.5rem 0; }
    .hero-mark { width:48px; height:48px; display:grid; place-items:center; border-radius:15px; color:#082018; font-size:24px; font-weight:800; background:linear-gradient(140deg,#77edc5,#7ea5ff); box-shadow:0 8px 34px rgba(102,227,187,.16); }
    .hero-title { color:var(--ink); font-size:1.85rem; font-weight:750; letter-spacing:-.04em; line-height:1.1; }
    .hero-subtitle { color:var(--muted); font-size:.92rem; margin-top:5px; }
    .section-note { color:var(--muted); margin-top:-.6rem; margin-bottom:1rem; font-size:.9rem; }
    .status-pill { display:inline-flex; align-items:center; gap:7px; padding:5px 10px; border:1px solid var(--line); border-radius:999px; color:var(--muted); font-size:.78rem; }
    .status-dot { width:8px; height:8px; display:inline-block; border-radius:50%; background:var(--mint); box-shadow:0 0 10px rgba(102,227,187,.55); }
    .status-dot.offline { background:var(--red); box-shadow:none; }
    div.stButton > button[kind="primary"] { background:linear-gradient(100deg,#5edcb4,#91b4ff); color:#081a19; border:0; font-weight:700; }
    div.stButton > button { border-radius:10px; }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data(ttl=10, show_spinner=False)
def api_get(path: str):
    try:
        response = httpx.get(f"{API_ROOT}{path}", timeout=2.5)
        response.raise_for_status()
        return response.json(), None
    except (httpx.HTTPError, ValueError) as exc:
        return None, str(exc)


@st.cache_data(ttl=1, show_spinner=False)
def api_get_live(path: str):
    """Fetch a live snapshot at most once per second across dashboard reruns."""
    try:
        response = httpx.get(f"{API_ROOT}{path}", timeout=2.5)
        response.raise_for_status()
        return response.json(), None
    except (httpx.HTTPError, ValueError) as exc:
        return None, str(exc)


@st.cache_data(ttl=10, show_spinner=False)
def load_table(table: str, limit: int = 1000) -> pd.DataFrame:
    allowed = {"requests", "inference_runs", "system_telemetry", "experiment_runs", "routing_decisions", "admission_decisions", "model_quality_evaluations", "model_routing_experiments"}
    if table not in allowed or not DATABASE_PATH.exists():
        return pd.DataFrame()
    try:
        with sqlite3.connect(DATABASE_PATH, timeout=2) as connection:
            return pd.read_sql_query(f"SELECT * FROM {table} ORDER BY rowid DESC LIMIT ?", connection, params=(limit,))
    except (sqlite3.Error, pd.errors.DatabaseError):
        return pd.DataFrame()


@st.cache_data(ttl=1, show_spinner=False)
def load_run_counts() -> dict[str, int]:
    """Count persisted outcomes so dashboard totals survive API restarts."""
    if not DATABASE_PATH.exists():
        return {"total": 0, "succeeded": 0, "failed": 0}
    try:
        with sqlite3.connect(DATABASE_PATH, timeout=2) as connection:
            row = connection.execute(
                "SELECT COUNT(*), COALESCE(SUM(CASE WHEN success=1 THEN 1 ELSE 0 END),0), "
                "COALESCE(SUM(CASE WHEN success=0 THEN 1 ELSE 0 END),0) FROM inference_runs"
            ).fetchone()
        return {"total": int(row[0]), "succeeded": int(row[1]), "failed": int(row[2])}
    except sqlite3.Error:
        return {"total": 0, "succeeded": 0, "failed": 0}


def format_value(value, suffix: str = "", digits: int = 1) -> str:
    if value is None or pd.isna(value):
        return "Unavailable"
    return f"{float(value):,.{digits}f}{suffix}"


def memory_label(used, total) -> str:
    if used is None or total is None or pd.isna(used) or pd.isna(total):
        return "N/A"
    return f"{float(used):.1f}/{float(total):.0f} GB"


def show_empty(message: str, detail: str | None = None) -> None:
    st.info(message, icon="ℹ️")
    if detail:
        st.caption(detail)


def gpu_status_panel(system: dict | None = None) -> None:
    """Compact live device and Ollama process status, keeping their scopes distinct."""
    if system is None:
        system, _ = api_get_live("/system/status")
    system=system or {}
    st.markdown("**GPU and Ollama status**")
    if not system.get("gpu_available"):
        st.info("GPU telemetry unavailable; Ollama may be using CPU or a non-NVIDIA device.")
    cols=st.columns(4)
    cols[0].metric("GPU",system.get("gpu_name") or "Unavailable")
    cols[1].metric("Device memory · used / total",memory_label(system.get("gpu_memory_used_gb"),system.get("gpu_memory_total_gb")))
    cols[2].metric("Device GPU utilization",format_value(system.get("gpu_utilization"),"%"))
    cols[3].metric("Ollama placement",system.get("ollama_processor_placement","unknown").upper())
    st.caption(f"Ollama loaded model: `{system.get('ollama_loaded_model') or 'none reported'}` · Device memory available: {format_value(system.get('gpu_memory_available_gb'),' GB',2)} · Sample: {system.get('timestamp') or 'unavailable'}")
    st.caption("GPU values describe the whole device. Ollama placement is from /api/ps and is not a per-request measurement.")


def render_line_chart(frame: pd.DataFrame, x_name: str, y_names: list[str], alt: str, height: int = 280) -> None:
    data = frame.reset_index() if frame.index.name == x_name else frame.copy()
    st.echarts_chart({
        "dataset": {"source": data},
        "tooltip": {"trigger": "axis"},
        "legend": {},
        "xAxis": {"type": "time" if pd.api.types.is_datetime64_any_dtype(data[x_name]) else "category"},
        "yAxis": {"type": "value"},
        "series": [{"type": "line", "name": name, "showSymbol": False,
                    "encode": {"x": x_name, "y": name}} for name in y_names],
    }, height=height, alt=alt)


def render_bar_chart(frame: pd.DataFrame, category: str, metrics: list[str], alt: str, height: int = 260) -> None:
    st.echarts_chart({
        "dataset": {"source": frame.reset_index() if frame.index.name == category else frame},
        "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
        "legend": {}, "xAxis": {"type": "category"}, "yAxis": {"type": "value"},
        "series": [{"type": "bar", "name": name, "encode": {"x": category, "y": name}} for name in metrics],
    }, height=height, alt=alt)


def header() -> tuple[dict | None, str | None]:
    health, error = api_get("/health")
    is_up = bool(health and health.get("backend_available"))
    dot_class = "status-dot" if is_up else "status-dot offline"
    state = "SERVICE ONLINE" if is_up else "API / BACKEND OFFLINE"
    st.markdown(
        f'<div class="hero"><div class="hero-mark">E</div><div><div class="hero-title">ElasticLLM</div>'
        f'<div class="hero-subtitle">Adaptive inference · local research console</div></div>'
        f'<div style="margin-left:auto"><span class="status-pill"><span class="{dot_class}"></span>{state}</span></div></div>',
        unsafe_allow_html=True,
    )
    if error:
        st.warning(f"The API is not reachable at {API_ROOT}. Start the backend with `python run.py` to enable live controls.")
    return health, error


def load_requests() -> pd.DataFrame:
    live, _ = api_get("/api/v1/requests?limit=200")
    stored = load_table("requests", 500)
    records: dict[str, dict] = {}
    if not stored.empty:
        for row in stored.to_dict("records"):
            row["result"] = json.loads(row["result"]) if row.get("result") else None
            records[row["request_id"]] = row
    if isinstance(live, list):
        for row in live:
            records[row["request_id"]] = row
    frame = pd.DataFrame(records.values())
    if not frame.empty and "submitted_at" in frame:
        frame = frame.sort_values("submitted_at", ascending=False, na_position="last")
    return frame


def experiment_frame() -> pd.DataFrame:
    source = load_table("experiment_runs", 1000)
    if source.empty:
        return pd.DataFrame()
    parsed = []
    for row in source.to_dict("records"):
        try:
            config = json.loads(row.get("config") or "{}")
            summary = json.loads(row.get("summary") or "{}")
        except (TypeError, ValueError):
            continue
        variability = summary.get("aggregate_variability", {})
        for metric in ("mean_latency_ms", "p95_latency_ms", "throughput_rps"):
            values = variability.get(metric, {})
            summary[f"{metric}_stdev"] = values.get("stdev") if isinstance(values, dict) else None
        for metric in ("mean_latency_ms", "median_latency_ms", "p95_latency_ms", "p99_latency_ms", "throughput_rps",
                       "mean_queue_wait_ms", "deadline_success_rate", "jain_fairness_queue_wait",
                       "jain_service_efficiency_fairness", "starvation_incidents", "cpu_mean_percent",
                       "ram_mean_percent", "gpu_mean_percent", "gpu_memory_mean_used_gb"):
            summary.setdefault(metric, None)
        parsed.append({**row, **config, **summary, "comparison_id": config.get("comparison_id", "legacy"), "repetition": config.get("repetition", 1)})
    return pd.DataFrame(parsed)


def render_overview() -> None:
    @st.fragment(run_every=1)
    def live_status():
        health, _ = api_get("/health")
        system, error = api_get_live("/system/status")
        run_counts = load_run_counts()
        models, _ = api_get("/api/v1/models")
        system = system or {}
        selected_model = (models or {}).get("default", settings.default_model)
        ready = bool(health and health.get("backend_available"))

        st.subheader("System Status", anchor=False)
        st.markdown('<div class="section-note">Live host and queue readings refresh every second. Historical telemetry and inference records come from results/elasticllm.db. Experiment prompts are synthetic; recorded inference metrics come from local Ollama runs.</div>', unsafe_allow_html=True)
        cards = st.columns(4)
        cards[0].metric("Ollama backend", "Online" if ready else "Offline", help="Ollama reachability; health check is cached briefly to avoid repeated probes")
        cards[1].metric("Active / waiting", f"{system.get('active_requests', 0)} / {system.get('waiting_requests', 0)}")
        cards[2].metric("Completed", run_counts["succeeded"])
        cards[3].metric("Failed", run_counts["failed"])
        st.caption(f"Persisted outcomes · {run_counts['total']:,} inference runs in SQLite. Live health and queue state come from the API.")
        st.caption(f"Model · `{selected_model}`　 |　 Policy · `{system.get('scheduling_policy', settings.scheduling_policy)}`　 |　 Workers · {system.get('active_workers', settings.worker_count)}")
        with st.expander("GPU and Ollama",expanded=False):
            gpu_status_panel(system)
        with st.expander("How requests flow",expanded=False):
            st.markdown("A **worker** takes an admitted request and calls Ollama. The **scheduling policy** chooses which waiting request runs next. **Automatic model routing** asks QARA to choose an installed model for each request. GPU utilization is whole-device activity, not a per-request reading.")
        if error:
            st.caption(f"Live API snapshot unavailable: {error}")

        host = st.columns(4)
        host[0].metric("CPU", format_value(system.get("cpu_percent"), "%"))
        host[1].metric("RAM", format_value(system.get("ram_percent"), "%"))
        host[2].metric("GPU utilization", format_value(system.get("gpu_utilization"), "%"))
        host[3].metric("GPU memory", memory_label(system.get("gpu_memory_used_gb"), system.get("gpu_memory_total_gb")))
        st.caption("GPU readings describe whole-device utilization and memory; they are not attributed to individual requests.")
        if system.get("timestamp"):
            st.caption(f"Latest host sample · {system['timestamp']}")

    @st.fragment(run_every=15)
    def historical_summary():
        st.caption("Historical charts and request records refresh every 15 seconds.")
        left, right = st.columns([1.55, 1])
        with left:
            st.subheader("Resource trend", anchor=False)
            telemetry = load_table("system_telemetry", 240)
            chart_columns = [column for column in ("cpu_percent", "ram_percent", "gpu_utilization") if not telemetry.empty and column in telemetry and telemetry[column].notna().any()]
            if telemetry.empty or not chart_columns:
                show_empty("No system telemetry recorded yet.", "Telemetry is collected while the backend is running.")
            else:
                telemetry = telemetry.sort_values("timestamp").tail(240).copy()
                telemetry["timestamp"] = pd.to_datetime(telemetry["timestamp"], errors="coerce")
                plotted = telemetry.dropna(subset=["timestamp"]).set_index("timestamp")[chart_columns].rename(columns={"cpu_percent": "CPU %", "ram_percent": "RAM %", "gpu_utilization": "GPU %"})
                if len(plotted) > 80: plotted = plotted.iloc[:: max(1, len(plotted) // 80)]
                render_line_chart(plotted, "timestamp", list(plotted.columns), "Host CPU, RAM, and GPU utilization over time", height=245)
        with right:
            st.subheader("Telemetry coverage", anchor=False)
            telemetry = load_table("system_telemetry", 240)
            if telemetry.empty:
                show_empty("No system telemetry recorded yet.", "Telemetry is collected while the backend is running.")
            else:
                st.metric("Recorded samples", f"{len(telemetry):,}")
                if "timestamp" in telemetry:
                    st.caption(f"Latest persisted sample · {telemetry['timestamp'].iloc[0]}")
                st.caption("Persisted host history is sampled by the backend. The live status panel above shows the latest API snapshot.")

        st.divider()
        recent_runs = load_table("inference_runs", 100)
        st.subheader("Recent inference", anchor=False)
        if recent_runs.empty:
            show_empty("No inference runs yet.", "Submit a request in the Requests tab to populate this view.")
        else:
            recent_runs = recent_runs.head(12).copy()
            st.dataframe(
                recent_runs[[c for c in ("request_id", "scheduling_policy", "queue_wait_ms", "end_to_end_ms", "tokens_per_second", "success") if c in recent_runs]],
                hide_index=True,
                width="stretch",
                alt="Most recent local inference outcomes and measured latency",
                column_config={
                    "request_id": st.column_config.TextColumn("Request", width="medium"),
                    "scheduling_policy": st.column_config.TextColumn("Policy"),
                    "queue_wait_ms": st.column_config.NumberColumn("Queue wait (ms)", format="%.0f"),
                    "end_to_end_ms": st.column_config.NumberColumn("Latency (ms)", format="%.0f"),
                    "tokens_per_second": st.column_config.NumberColumn("Tokens / sec", format="%.1f"),
                    "success": st.column_config.CheckboxColumn("Succeeded"),
                },
            )

    live_status()
    historical_summary()


def render_requests() -> None:
    st.subheader("Request center", anchor=False)
    st.markdown('<div class="section-note">Submit work to the gateway queue, inspect outcomes, or cancel work that has not started.</div>', unsafe_allow_html=True)
    model_data, _ = api_get("/api/v1/models")
    installed = model_data.get("available", []) if isinstance(model_data, dict) else []
    with st.form("request-submit", clear_on_submit=True):
        prompt = st.text_area("Prompt", placeholder="Ask the local model something…", height=130)
        col_a, col_b, col_c, col_d = st.columns([1, 1, 1, 1])
        task_type = col_a.selectbox("Task type", ["general", "coding", "summarization", "analysis"])
        max_tokens = col_b.number_input("Output token limit", min_value=1, max_value=settings.max_output_tokens, value=min(128, settings.max_output_tokens), step=16)
        priority = col_c.slider("Priority", min_value=0, max_value=10, value=0)
        deadline = col_d.number_input("Deadline (ms; 0 = none)", min_value=0, max_value=3_600_000, value=0, step=500)
        auto_route = st.checkbox("Automatic QARA routing", value=True, help="Select among currently installed Ollama models using measured quality, latency, and current resource pressure.")
        chosen_model = st.selectbox("Model", installed or [settings.default_model], disabled=auto_route,
                                    help="Used when automatic routing is off. Only installed models are offered.")
        submitted = st.form_submit_button("Queue request", type="primary", width="stretch")
    if submitted:
        if not prompt.strip():
            st.error("Enter a prompt before submitting.")
        else:
            try:
                response = httpx.post(
                    f"{API_ROOT}/api/v1/requests",
                    json={"prompt": prompt, "task_type": task_type, "max_output_tokens": int(max_tokens), "priority": priority,
                          "deadline_ms": int(deadline) if deadline else None, "auto_route": auto_route,
                          "model": chosen_model if not auto_route else None},
                    timeout=8,
                )
                response.raise_for_status()
                st.session_state["last_request_id"] = response.json()["request_id"]
                api_get.clear()
                load_table.clear()
                st.success(f"Request queued · `{st.session_state['last_request_id']}`")
            except httpx.HTTPStatusError as exc:
                st.error(f"Request rejected ({exc.response.status_code}): {exc.response.text}")
            except httpx.HTTPError as exc:
                st.error(f"Could not reach the ElasticLLM API: {exc}")

    st.divider()
    st.subheader("Recent requests", anchor=False)
    frame = load_requests()
    if frame.empty:
        show_empty("No requests to display yet.", "Requests appear here as soon as they enter the gateway.")
        return
    display = frame.copy()
    if "prompt" in display:
        display["prompt_preview"] = display["prompt"].fillna("").str.replace(r"\s+", " ", regex=True).str.slice(0, 100)
    if "selected_model" in display or "model" in display:
        selected_model = display["selected_model"] if "selected_model" in display else pd.Series(index=display.index, dtype="object")
        actual_model = display["model"] if "model" in display else pd.Series(index=display.index, dtype="object")
        display["model_display"] = selected_model.combine_first(actual_model)
    if "request_id" in display:
        display["request_id_short"] = display["request_id"].astype(str).str.slice(0, 8)
    view_columns = [c for c in ("request_id_short", "status", "task_type", "model_display", "queue_wait_ms", "prompt_preview") if c in display]
    st.dataframe(display[view_columns], hide_index=True, width="stretch", height=310,
                 alt="Pending and recent requests with status, model, wait time, and prompt preview",
                 column_config={"request_id_short": st.column_config.TextColumn("Request", width="small"),
                                "status": st.column_config.TextColumn("Status"),
                                "model_display": st.column_config.TextColumn("Model", width="medium"),
                                "prompt_preview": st.column_config.TextColumn("Prompt", width="medium"),
                                "queue_wait_ms": st.column_config.NumberColumn("Queue wait (ms)", format="%.0f")})
    ids = display["request_id"].dropna().astype(str).tolist()
    selected_id = st.selectbox("Inspect request", ids, index=ids.index(st.session_state["last_request_id"]) if st.session_state.get("last_request_id") in ids else 0)
    selected = next((row for row in frame.to_dict("records") if str(row.get("request_id")) == selected_id), {})
    with st.expander("Request details", expanded=bool(st.session_state.get("last_request_id") == selected_id)):
        st.write({k: selected.get(k) for k in ("request_id", "status", "task_type", "selected_model", "model", "routing_reason", "submitted_at", "queue_wait_ms", "error") if selected.get(k) is not None})
        st.markdown("**Prompt**")
        st.text(selected.get("prompt") or "Prompt not present in retained request data.")
        result = selected.get("result")
        if isinstance(result, str):
            try: result = json.loads(result)
            except ValueError: pass
        if isinstance(result, dict):
            st.markdown("**Response**")
            st.write(result.get("text", ""))
            details = {k: result.get(k) for k in ("model", "prompt_tokens", "generated_tokens", "backend_duration_ms", "end_to_end_ms", "ttft_ms")}
            st.json(details)
    if selected.get("status") == "PENDING" and st.button("Cancel selected request", key="cancel-request"):
        try:
            response = httpx.post(f"{API_ROOT}/api/v1/requests/{selected_id}/cancel", timeout=5)
            response.raise_for_status(); api_get.clear(); st.success("Request cancelled."); st.rerun()
        except httpx.HTTPError as exc:
            st.error(f"Could not cancel request: {exc}")


def render_model_routing_results() -> None:
    st.subheader("Model Routing Results",anchor=False)
    frame=load_table("model_routing_experiments",1000)
    if frame.empty:
        show_empty("No model-routing experiment results yet.","Run one above; results come from persisted experiment and request records.")
        gpu_status_panel()
        return
    ids=frame.sort_values("completed_at",ascending=False)["experiment_id"].drop_duplicates().tolist()
    chosen=st.selectbox("Model-routing experiment",ids,key="routing-exp-id")
    group=frame[frame.experiment_id==chosen]
    configs=group.configuration.astype(str).tolist()
    config_name=st.selectbox("Configuration",configs,key="routing-exp-config")
    result=group[group.configuration==config_name].iloc[0]
    summary=json.loads(result.summary) if isinstance(result.summary,str) else result.summary
    requests=[]
    try:
        with sqlite3.connect(DATABASE_PATH,timeout=2) as connection:
            requests=pd.read_sql_query("SELECT l.sequence,r.request_id,r.task_type,r.status,r.model selected_model,r.routing_reason,r.error,ir.dispatch_at,ir.queue_wait_ms,ir.backend_duration_ms,ir.end_to_end_ms,ir.success FROM model_routing_experiment_requests l JOIN requests r USING(request_id) LEFT JOIN inference_runs ir USING(request_id) WHERE l.experiment_id=? AND l.configuration=? ORDER BY ir.dispatch_at,l.sequence",connection,params=(chosen,config_name)).to_dict("records")
    except sqlite3.Error: pass
    cards=st.columns(5)
    for col,label,key in zip(cards,["Submitted","Succeeded","Failed","Distinct models","Model switches"],["submitted","succeeded","failed","distinct_models","model_switches"]): col.metric(label,summary.get(key,"—"))
    st.write({"Average response latency (ms)":summary.get("average_latency_ms"),"P95 latency (ms)":summary.get("p95_latency_ms"),"Experiment duration (s)":summary.get("duration_seconds"),"Throughput (requests/s)":summary.get("throughput_rps"),"Mode":result["mode"],"Model":result.get("model")})
    st.markdown("**Requests handled by model**")
    if requests:
        from app.experiments.routing_results import model_distribution
        distribution=pd.DataFrame(model_distribution(requests))
        st.dataframe(distribution,hide_index=True,width="stretch",alt="Model selection count and share")
        if not distribution.empty: st.bar_chart(distribution.set_index("model")[["requests"]])
        history=pd.DataFrame(requests).sort_values(["dispatch_at","sequence"],na_position="last").reset_index(drop=True)
        from app.experiments.routing_results import display_routing_reason
        history["routing_mode"]=result["mode"]
        history["routing_reason"]=history.routing_reason.map(display_routing_reason)
        history["model_switch"]=history.selected_model.ne(history.selected_model.shift()) & history.selected_model.notna() & history.selected_model.shift().notna()
        history.insert(0,"execution_order",range(1,len(history)+1))
        st.markdown("**Request routing history**")
        st.dataframe(history[[c for c in ("execution_order","request_id","task_type","selected_model","routing_mode","routing_reason","queue_wait_ms","backend_duration_ms","status") if c in history]],hide_index=True,width="stretch",alt="Request-level model routing decisions and measured timings")
        st.markdown("**Model selections over execution order**")
        st.dataframe(history[[c for c in ("execution_order","selected_model","model_switch") if c in history]],hide_index=True,width="stretch")
    else: show_empty("No linked request records are available for this configuration.")
    st.markdown("**GPU status during result review**")
    gpu_status_panel()


def render_experiments() -> None:
    st.subheader("Run Experiments", anchor=False)
    st.markdown('<div class="section-note">Compare scheduling policies or compare fixed-model runs with automatic QARA routing using measured request records.</div>', unsafe_allow_html=True)
    experiment_type=st.selectbox("Experiment type",["Scheduling Comparison","Model Routing Comparison"],key="experiment-type")
    if experiment_type=="Model Routing Comparison":
        models,_=api_get("/api/v1/models")
        installed=(models or {}).get("available",[])
        with st.container(border=True):
            st.markdown("**Model routing configuration**")
            mode=st.selectbox("Routing setup",["Automatic QARA Routing","Fixed Model","Fixed Model Baselines"],help="Baselines run selected models separately on the same seeded prompts. Scheduler settings are held as they are.")
            selected=[]
            if mode=="Fixed Model": selected=[st.selectbox("Installed model",installed or ["No models available"],disabled=not installed)] if installed else []
            elif mode=="Fixed Model Baselines": selected=st.multiselect("Models to compare",installed,default=installed[:min(2,len(installed))])
            col_a,col_b,col_c=st.columns(3)
            count=col_a.number_input("Requests per configuration",1,1000,20,step=5,key="routing-count")
            arrival=col_b.number_input("Arrival rate (requests / sec)",0.01,100.0,1.0,step=.25,key="routing-arrival")
            seed=col_c.number_input("Workload seed",0,2_147_483_647,42,key="routing-seed")
            scenario=st.selectbox("Workload",["short","long","mixed","priorities","deadlines","burst","overload","recovery"],key="routing-scenario")
            if st.button("Run model-routing comparison",type="primary",disabled=(mode!="Automatic QARA Routing" and not selected)):
                payload={"mode":{"Automatic QARA Routing":"automatic","Fixed Model":"fixed","Fixed Model Baselines":"baselines"}[mode],"models":selected,"count":int(count),"arrival_rate":float(arrival),"scenario":scenario,"seed":int(seed)}
                try:
                    response=httpx.post(f"{API_ROOT}/api/v1/experiments/model-routing/run",json=payload,timeout=8); response.raise_for_status()
                    st.session_state["active_experiment_id"]=response.json()["experiment_id"]; st.success(f"Experiment started · `{st.session_state['active_experiment_id']}`")
                except httpx.HTTPError as exc: st.error(f"Could not start model-routing experiment: {exc}")
        active_id=st.session_state.get("active_experiment_id")
        if active_id:
            state,_=api_get(f"/api/v1/experiments/{active_id}")
            if state and state.get("status")=="RUNNING": st.info(f"Experiment `{active_id}` is running. Requests are processed by the configured worker count.")
            elif state and state.get("status")=="FAILED": st.error(state.get("error","Experiment failed"))
        render_model_routing_results()
        return
    st.markdown('<div class="section-note">Compare FIFO, SJF, priority, and RAADS on the same seeded arrival trace. Only measured outcomes are reported.</div>', unsafe_allow_html=True)
    with st.container(border=True):
        st.markdown("**New policy comparison**")
        col_a, col_b, col_c, col_d, col_e = st.columns([1, 1, 1, 1, 1])
        count = col_a.number_input("Requests per policy", min_value=1, max_value=1000, value=100, step=10)
        arrival = col_b.number_input("Arrival rate (requests / sec)", min_value=0.01, max_value=100.0, value=1.0, step=0.25)
        repetitions = col_c.number_input("Repetitions", min_value=1, max_value=10, value=1)
        scenario = col_d.selectbox("Workload scenario", ["short", "long", "mixed", "priorities", "deadlines", "burst", "overload", "recovery"])
        seed = col_e.number_input("Random seed", min_value=0, max_value=2_147_483_647, value=42)
        if st.button("Start comparison", type="primary", width="stretch"):
            try:
                response = httpx.post(f"{API_ROOT}/api/v1/experiments/run", params={"count": int(count), "arrival_rate": arrival,
                    "repetitions": int(repetitions), "scenario": scenario, "seed": int(seed)}, timeout=8)
                response.raise_for_status()
                st.session_state["active_experiment_id"] = response.json()["experiment_id"]
                st.success(f"Experiment started · `{st.session_state['active_experiment_id']}`")
            except httpx.HTTPStatusError as exc:
                st.error(f"Experiment could not start ({exc.response.status_code}): {exc.response.text}")
            except httpx.HTTPError as exc:
                st.error(f"Could not reach the ElasticLLM API: {exc}")
    active_id = st.session_state.get("active_experiment_id")
    if active_id:
        state, _ = api_get(f"/api/v1/experiments/{active_id}")
        if state and state.get("status") == "RUNNING":
            st.info(f"Experiment `{active_id}` is running. Results appear here when each policy finishes.")
        elif state and state.get("status") == "FAILED":
            st.error(f"Experiment failed: {state.get('error', 'Unknown error')}")
        elif state:
            st.success("Experiment completed. Its measured summary is saved in SQLite and CSV.")

    frame = experiment_frame()
    if frame.empty:
        show_empty("No experiment summaries recorded yet.", "Start a comparison above. Its real outcomes will appear here.")
        return
    st.divider()
    st.subheader("Measured policy results", anchor=False)
    comparison_ids = frame.sort_values("started_at", ascending=False)["comparison_id"].dropna().astype(str).drop_duplicates().tolist()
    def comparison_label(value):
        if value == "legacy": return "Historical runs (unbatched)"
        matches = frame[frame["comparison_id"].astype(str) == value]
        timestamp = pd.to_datetime(matches["started_at"], errors="coerce").max()
        return f"{timestamp:%b %d, %H:%M} · {value[:8]}" if pd.notna(timestamp) else value[:8]
    chosen_comparison = st.selectbox("Comparison batch", comparison_ids, format_func=comparison_label, key="comparison-batch")
    latest = frame[frame["comparison_id"].astype(str) == chosen_comparison].sort_values(["repetition", "policy"])
    if chosen_comparison == "legacy":
        st.caption("These older summaries do not carry a comparison-batch ID, so they may include runs from different settings.")
    if "adaptive" in latest["policy"].values:
        latest["policy"] = latest["policy"].replace("adaptive", "raads")
    policies_in_batch = set(latest["policy"].dropna())
    missing_policies = {"fifo", "sjf", "priority", "raads"} - policies_in_batch
    if missing_policies:
        st.warning("This batch is incomplete; missing policies: " + ", ".join(sorted(missing_policies)))
    policy_summary = latest.groupby("policy", dropna=True).agg(
        runs=("experiment_id", "count"),
        completed=("completed", "sum"),
        throughput_rps=("throughput_rps", "mean"),
        mean_latency_ms=("mean_latency_ms", "mean"),
        p95_latency_ms=("p95_latency_ms", "mean"),
        median_latency_ms=("median_latency_ms", "mean"),
        p99_latency_ms=("p99_latency_ms", "mean"),
        mean_queue_wait_ms=("mean_queue_wait_ms", "mean"),
        deadline_success_rate=("deadline_success_rate", "mean"),
        fairness=("jain_fairness_queue_wait", "mean"),
        starvation_incidents=("starvation_incidents", "mean"),
        cpu_mean_percent=("cpu_mean_percent", "mean"),
        ram_mean_percent=("ram_mean_percent", "mean"),
        gpu_mean_percent=("gpu_mean_percent", "mean"),
        gpu_memory_mean_used_gb=("gpu_memory_mean_used_gb", "mean"),
        mean_latency_stdev=("mean_latency_ms_stdev", "mean"),
        p95_latency_stdev=("p95_latency_ms_stdev", "mean"),
        throughput_stdev=("throughput_rps_stdev", "mean"),
    ).reset_index()
    st.dataframe(policy_summary, hide_index=True, width="stretch", alt="Measured policy comparison results by scheduling algorithm", column_config={
        "policy": st.column_config.TextColumn("Scheduling policy"),
        "runs": st.column_config.NumberColumn("Runs", format="%d"),
        "completed": st.column_config.NumberColumn("Completed", format="%d"),
        "throughput_rps": st.column_config.NumberColumn("Throughput (req/s)", format="%.2f"),
        "mean_latency_ms": st.column_config.NumberColumn("Mean latency (ms)", format="%.0f"),
        "p95_latency_ms": st.column_config.NumberColumn("P95 latency (ms)", format="%.0f"),
        "median_latency_ms": st.column_config.NumberColumn("Median latency (ms)", format="%.0f"),
        "p99_latency_ms": st.column_config.NumberColumn("P99 latency (ms)", format="%.0f"),
        "mean_queue_wait_ms": st.column_config.NumberColumn("Mean queue wait (ms)", format="%.0f"),
        "deadline_success_rate": st.column_config.NumberColumn("Deadline success", format="percent"),
        "fairness": st.column_config.NumberColumn("Jain fairness", format="%.3f"),
        "mean_latency_stdev": st.column_config.NumberColumn("Mean latency SD (ms)", format="%.0f"),
        "p95_latency_stdev": st.column_config.NumberColumn("P95 latency SD (ms)", format="%.0f"),
        "throughput_stdev": st.column_config.NumberColumn("Throughput SD", format="%.2f"),
        "starvation_incidents": st.column_config.NumberColumn("Starvation incidents", format="%.1f"),
        "cpu_mean_percent": st.column_config.NumberColumn("CPU mean (%)", format="%.1f"),
        "ram_mean_percent": st.column_config.NumberColumn("RAM mean (%)", format="%.1f"),
        "gpu_mean_percent": st.column_config.NumberColumn("GPU mean (%)", format="%.1f"),
        "gpu_memory_mean_used_gb": st.column_config.NumberColumn("GPU memory mean (GB)", format="%.2f"),
    })
    csv_bytes = latest.to_csv(index=False).encode("utf-8")
    st.download_button("Download this batch as CSV", csv_bytes, file_name=f"elasticllm-{chosen_comparison[:8]}.csv", mime="text/csv")
    left, right = st.columns(2)
    with left:
        chart = policy_summary.set_index("policy")[["mean_latency_ms", "p95_latency_ms"]].dropna(how="all")
        if not chart.empty:
            st.markdown("**Latency by policy · ms**")
            render_bar_chart(chart, "policy", list(chart.columns), "Mean and p95 response time comparison across scheduling policies")
    with right:
        chart = policy_summary.set_index("policy")[["throughput_rps"]].dropna(how="all")
        if not chart.empty:
            st.markdown("**Observed throughput · requests / second**")
            render_bar_chart(chart, "policy", list(chart.columns), "Measured throughput comparison across scheduling policies")
    with st.expander("Recent experiment runs"):
        st.dataframe(latest[[c for c in ("experiment_id", "started_at", "scenario", "policy", "repetition", "completed", "failed", "throughput_rps", "mean_latency_ms") if c in latest]], hide_index=True, width="stretch", alt="Recent measured experiment repetitions")


def render_scheduling() -> None:
    st.subheader("Scheduling and admission", anchor=False)
    st.markdown("RAADS ranks the shared pending queue using estimated runtime, normalized wait age, and deadline urgency. Resource admission is a separate global gate; device memory readings are not request-level estimates.")
    preview, error = api_get("/api/v1/scheduler/preview")
    queue, _ = api_get("/api/v1/queue")
    if error or preview is None:
        show_empty("Scheduler details are unavailable while the API is offline.", f"API address: {API_ROOT}")
        return

    admission = preview.get("admission") or {}
    current_policy = preview.get("policy", "unknown")
    stats = st.columns(4)
    stats[0].metric("Current policy", current_policy.upper())
    stats[1].metric("Pending", (queue or {}).get("waiting", 0))
    stats[2].metric("Admission", "Eligible" if admission.get("eligible") else "Waiting")
    rate = preview.get("throughput_tokens_per_second")
    stats[3].metric("Estimate rate", f"{rate:.1f} tok/s" if rate else "Fallback rate")
    st.caption(f"Execution estimate source: {preview.get('estimate_source', 'unknown')}. {admission.get('reason', '')}")

    rows = preview.get("requests", [])
    queued = {row.get("request_id"): row for row in (queue or {}).get("requests", [])}
    if not rows:
        show_empty("The pending queue is empty.", "New requests appear here with their policy rank and scheduling signals.")
    else:
        selected_id = preview.get("selected_request_id")
        selected = next((row for row in rows if row.get("request_id") == selected_id), rows[0])
        if current_policy == "raads":
            st.info(f"RAADS selected `{selected_id[:8]}`. {selected.get('reason', '')}")
        details = []
        for row in rows:
            waiting_request = queued.get(row["request_id"], {})
            details.append({
                "position": row.get("position"), "request": row["request_id"][:8],
                "priority": row.get("priority"), "estimated_execution_seconds": row.get("estimated_execution_time_seconds"),
                "waiting_seconds": row.get("waiting_time_seconds"), "deadline_ms": row.get("deadline_ms"),
                "deadline_urgency": row.get("deadline_urgency_normalized"), "RAADS_score": row.get("score"),
                "admission_wait": waiting_request.get("admission_wait_reason"), "selection_reason": row.get("reason"),
            })
        st.dataframe(pd.DataFrame(details), hide_index=True, width="stretch", height=300,
                     alt="Requests ordered by the active scheduler with estimates, age, urgency, and admission state",
                     column_config={
                         "estimated_execution_seconds": st.column_config.NumberColumn("Estimate (s)", format="%.2f"),
                         "waiting_seconds": st.column_config.NumberColumn("Wait (s)", format="%.1f"),
                         "deadline_urgency": st.column_config.NumberColumn("Urgency", format="%.3f"),
                         "RAADS_score": st.column_config.NumberColumn("RAADS score", format="%.4f"),
                         "selection_reason": st.column_config.TextColumn("Why this rank", width="large"),
                         "admission_wait": st.column_config.TextColumn("Admission", width="large"),
                     })

    st.divider()
    st.subheader("Recent admission decisions", anchor=False)
    decisions = load_table("admission_decisions", 100)
    if decisions.empty:
        show_empty("No admission decisions are stored yet.")
    else:
        decisions["decision"] = decisions["admitted"].map({1: "Admitted", 0: "Waited for resources"}).fillna("Unknown")
        st.dataframe(decisions[[c for c in ("created_at", "request_id", "decision", "reason") if c in decisions]],
                     hide_index=True, width="stretch", alt="Recent global resource admission decisions and recorded reasons")

    st.divider()
    st.subheader("Policy performance comparison", anchor=False)
    experiments = experiment_frame()
    if experiments.empty:
        show_empty("No comparison measurements are available yet.", "Run a scenario from the Experiments tab to populate these charts.")
        return
    if "adaptive" in experiments["policy"].values:
        experiments["policy"] = experiments["policy"].replace("adaptive", "raads")
    if "scenario" in experiments:
        scenarios = sorted(experiments["scenario"].dropna().astype(str).unique())
        scenario_choice = st.selectbox("Measured workload", scenarios, key="schedule-scenario") if scenarios else None
        if scenario_choice:
            experiments = experiments[experiments["scenario"].astype(str) == scenario_choice]
    comparison = experiments.groupby("policy", dropna=True).agg(
        mean_response_ms=("mean_latency_ms", "mean"), p95_response_ms=("p95_latency_ms", "mean"),
        throughput_rps=("throughput_rps", "mean"), deadline_success=("deadline_success_rate", "mean"),
        fairness=("jain_service_efficiency_fairness", "mean"),
        starvation_incidents=("starvation_incidents", "mean"),
        median_response_ms=("median_latency_ms", "mean"),
        p99_response_ms=("p99_latency_ms", "mean"),
    ).reset_index()
    left, right = st.columns(2)
    with left:
        render_bar_chart(comparison[["policy", "mean_response_ms", "p95_response_ms"]], "policy",
                         ["mean_response_ms", "p95_response_ms"], "Measured response time by policy")
    with right:
        render_bar_chart(comparison[["policy", "throughput_rps"]], "policy", ["throughput_rps"],
                         "Measured request throughput by policy")
    st.dataframe(comparison, hide_index=True, width="stretch", alt="Measured latency, throughput, deadline, and fairness metrics by scheduler")


def render_models() -> None:
    st.subheader("Model Management", anchor=False)
    st.markdown('<div class="section-note">Installed Ollama models, observed performance, and transparent QARA decisions.</div>', unsafe_allow_html=True)
    if st.button("Refresh installed models", key="refresh-models"):
        try:
            response=httpx.post(f"{API_ROOT}/api/v1/models/refresh",timeout=8); response.raise_for_status()
            api_get.clear(); st.success("Model list refreshed from Ollama."); st.rerun()
        except httpx.HTTPError as exc: st.error(f"Model refresh failed: {exc}")
    inventory, inventory_error=api_get("/api/v1/models")
    if inventory_error or not isinstance(inventory,dict):
        show_empty("Model registry is unavailable.", inventory_error); return
    installed=inventory.get("available",[])
    st.caption(f"Default model: `{inventory.get('default')}` · Last refreshed: {inventory.get('last_refreshed') or 'not yet'}")
    if installed:
        default_choice=st.selectbox("Default model for QARA tie breaks",installed,index=installed.index(inventory["default"]) if inventory.get("default") in installed else 0,key="default-model-choice")
        if st.button("Set runtime default model",key="set-default-model"):
            try:
                response=httpx.put(f"{API_ROOT}/api/v1/models/default",json={"model":default_choice},timeout=5); response.raise_for_status()
                api_get.clear(); st.success("Runtime default model updated. Set ELASTICLLM_DEFAULT_MODEL in config for restart persistence."); st.rerun()
            except httpx.HTTPError as exc: st.error(f"Could not update default model: {exc}")
    if inventory.get("error"): st.warning(f"Ollama discovery error: {inventory['error']}")
    models=pd.DataFrame(inventory.get("models",[]))
    if models.empty: show_empty("Ollama reports no installed models.", "Install models with Ollama, then refresh this list.")
    else:
        shown=[name for name in ("name","identifier","family","parameter_size","quantization","context_length","size_bytes","available","modified_at","average_latency_ms","output_tokens_per_second","quality_scores") if name in models]
        st.dataframe(models[shown],hide_index=True,width="stretch",alt="Installed Ollama models and registry metadata")
    comparison,_=api_get("/api/v1/models/comparison")
    if installed and st.button("Run sequential model benchmark",key="run-model-benchmark"):
        with st.spinner("Running the same seeded prompt suite on each installed model in sequence…"):
            try:
                response=httpx.post(f"{API_ROOT}/api/v1/models/benchmark?seed=42",timeout=900); response.raise_for_status()
                result=response.json(); api_get.clear(); load_table.clear()
                st.success(f"Benchmark {result['benchmark_id']} completed. {len(result['runs'])} model runs recorded.")
            except httpx.HTTPError as exc: st.error(f"Benchmark failed: {exc}")
    st.markdown("#### Measured comparisons")
    if comparison:
        compare=pd.DataFrame(comparison)
        st.dataframe(compare,hide_index=True,width="stretch",alt="Observed model latency and output throughput")
        if "average_latency_ms" in compare and compare["average_latency_ms"].notna().any():
            chart=compare.dropna(subset=["average_latency_ms"])[["model","average_latency_ms"]].set_index("model")
            st.bar_chart(chart)
        if "average_output_tokens_per_second" in compare and compare["average_output_tokens_per_second"].notna().any():
            st.bar_chart(compare.dropna(subset=["average_output_tokens_per_second"]).set_index("model")[["average_output_tokens_per_second"]])
    else: show_empty("No per-model latency or throughput measurements yet.", "Measurements appear after requests execute on each model.")
    quality=load_table("model_quality_evaluations",1000)
    st.markdown("#### Quality evaluations")
    if quality.empty: show_empty("No answer quality evaluations recorded.", "Quality remains unscored until benchmark evaluation results are added.")
    else: st.dataframe(quality,hide_index=True,width="stretch")
    benchmark_rows=load_table("model_benchmark_runs",1000)
    st.markdown("#### Benchmark measurements")
    if benchmark_rows.empty: show_empty("No benchmark runs recorded.")
    else:
        columns=[c for c in ("benchmark_id","seed","model","task_type","total_latency_ms","ttft_ms","input_tokens","output_tokens","output_tokens_per_second","cpu_percent","ram_used_gb","gpu_utilization","gpu_memory_used_gb","gpu_memory_total_gb") if c in benchmark_rows]
        st.dataframe(benchmark_rows[columns],hide_index=True,width="stretch",alt="Measured sequential per-model benchmark results")
    decisions,_=api_get("/api/v1/models/routing-decisions")
    st.markdown("#### Routing decision history")
    if decisions: st.dataframe(pd.DataFrame(decisions),hide_index=True,width="stretch",alt="Persisted QARA routing decisions")
    else: show_empty("No routing decisions recorded yet.")


def render_resources() -> None:
    st.subheader("Resource monitor", anchor=False)
    st.markdown('<div class="section-note">Host-level readings collected by psutil and nvidia-smi. GPU values are not attributed to individual prompts.</div>', unsafe_allow_html=True)
    telemetry = load_table("system_telemetry", 2000)
    if telemetry.empty:
        show_empty("No telemetry samples recorded.", "Keep the API server running; it records a sample at the configured interval.")
    else:
        telemetry = telemetry.sort_values("timestamp").copy()
        telemetry["timestamp"] = pd.to_datetime(telemetry["timestamp"], errors="coerce")
        telemetry = telemetry.dropna(subset=["timestamp"])
        latest = telemetry.iloc[-1]
        cards = st.columns(4)
        cards[0].metric("CPU utilization", format_value(latest.get("cpu_percent"), "%"))
        cards[1].metric("RAM utilization", format_value(latest.get("ram_percent"), "%"))
        cards[2].metric("GPU utilization", format_value(latest.get("gpu_utilization"), "%"))
        memory_used, memory_total = latest.get("gpu_memory_used_gb"), latest.get("gpu_memory_total_gb")
        cards[3].metric("GPU memory", memory_label(memory_used, memory_total))
        st.markdown("**Utilization over time**")
        columns = [name for name in ("cpu_percent", "ram_percent", "gpu_utilization") if name in telemetry and telemetry[name].notna().any()]
        if columns:
            plotted = telemetry.set_index("timestamp")[columns].rename(columns={"cpu_percent": "CPU %", "ram_percent": "RAM %", "gpu_utilization": "GPU %"})
            if len(plotted) > 180: plotted = plotted.iloc[:: max(1, len(plotted) // 180)]
            render_line_chart(plotted, "timestamp", list(plotted.columns), "Host CPU, RAM, and GPU utilization over time", height=350)
        mem_columns = [name for name in ("gpu_memory_used_gb", "gpu_memory_total_gb") if name in telemetry and telemetry[name].notna().any()]
        if mem_columns:
            st.markdown("**GPU memory · GB**")
            memory_plot = telemetry.set_index("timestamp")[mem_columns].rename(columns={"gpu_memory_used_gb": "Used", "gpu_memory_total_gb": "Total"})
            render_line_chart(memory_plot, "timestamp", list(memory_plot.columns), "Whole-device GPU memory use and total capacity over time", height=220)
    st.divider()
    queue, queue_error = api_get("/api/v1/queue")
    system, _ = api_get("/system/status")
    left, right = st.columns(2)
    with left:
        st.markdown("**Worker pool**")
        if system:
            st.write({"Active workers": system.get("active_workers"), "Active requests": system.get("active_requests"), "Scheduler": system.get("scheduling_policy")})
        else:
            show_empty("Worker status is unavailable while the API is offline.")
    with right:
        st.markdown("**Admission and queue**")
        if queue:
            st.write({"Active admitted": queue.get("active"), "Waiting": queue.get("waiting"), "Queue capacity": queue.get("max_size")})
        elif queue_error:
            show_empty("Queue status is unavailable while the API is offline.")


health, _ = header()
with st.sidebar:
    st.markdown("### Research console")
    st.caption("Local gateway · Ollama backend")
    if health and health.get("backend_available"):
        st.success("Inference backend connected", icon="🟢")
    else:
        st.warning("Backend not connected", icon="⚠️")
    st.markdown(f"**Model**\n\n`{(health or {}).get('model', settings.default_model)}`")
    st.markdown(f"**Scheduler**\n\n`{settings.scheduling_policy}`")
    st.markdown(f"**Concurrency**\n\n`{settings.max_concurrency}`")
    st.divider()
    if st.button("Refresh data", width="stretch"):
        api_get.clear(); load_table.clear(); load_run_counts.clear(); st.rerun()
    st.link_button("Open API docs", f"{API_ROOT}/docs", width="stretch")
    st.caption("Dashboard and API are bound to this computer only.")

overview_tab, scheduling_tab, requests_tab, experiments_tab, resources_tab, models_tab = st.tabs(["Overview", "Scheduling", "Requests", "Experiments", "Resources", "Models"])
with overview_tab:
    render_overview()
with scheduling_tab:
    render_scheduling()
with requests_tab:
    render_requests()
with experiments_tab:
    render_experiments()
with resources_tab:
    render_resources()
with models_tab:
    render_models()
