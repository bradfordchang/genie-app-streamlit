"""Streamlit Genie Chat App — single-file replacement for React+FastAPI."""

import os
import time

import streamlit as st
from databricks.sdk import WorkspaceClient
from dotenv import load_dotenv

load_dotenv()

# ── Constants ────────────────────────────────────────────────────────────────

GENIE_SPACE_ID = os.environ.get("GENIE_SPACE_ID", "")

STATUS_LABELS = {
    "SUBMITTED": "Submitting...",
    "FETCHING_METADATA": "Reading table schemas...",
    "FILTERING_CONTEXT": "Analyzing context...",
    "ASKING_AI": "Generating SQL query...",
    "PENDING_WAREHOUSE": "Starting warehouse...",
    "EXECUTING_QUERY": "Running query...",
    "COMPLETED": "Done",
    "FAILED": "Failed",
    "CANCELLED": "Cancelled",
}

MAX_RESULT_ROWS = 100
POLL_INTERVAL = 1.5
MAX_POLL_TIME = 300  # 5 minutes


# ── Auth ─────────────────────────────────────────────────────────────────────

def get_client() -> WorkspaceClient:
    """Create WorkspaceClient from forwarded token (Databricks App) or local auth."""
    token = st.context.headers.get("x-forwarded-access-token")
    host = os.environ.get("DATABRICKS_HOST", "")

    if token:
        if host and not host.startswith("http"):
            host = f"https://{host}"
        return WorkspaceClient(host=host, token=token)

    profile = os.environ.get("DATABRICKS_CONFIG_PROFILE")
    return WorkspaceClient(profile=profile)


# ── Genie polling ────────────────────────────────────────────────────────────

def poll_genie(client: WorkspaceClient, space_id: str, question: str,
               conversation_id: str | None = None):
    """Poll Genie API, streaming each piece to the UI as it arrives.

    Returns dict with keys: conversation_id, sql, description, columns, rows,
    row_count, text, suggestions, error.
    """
    import pandas as pd

    result = {
        "conversation_id": None,
        "sql": None,
        "description": None,
        "columns": None,
        "rows": None,
        "row_count": 0,
        "text": None,
        "suggestions": [],
        "error": None,
    }

    # Pre-allocate placeholders so content appears in stable order
    status_placeholder = st.empty()
    sql_placeholder = st.empty()
    description_placeholder = st.empty()
    table_placeholder = st.empty()
    row_count_placeholder = st.empty()
    error_placeholder = st.empty()
    text_placeholder = st.empty()

    status_placeholder.caption("Thinking...")

    try:
        # 1. Start conversation or follow-up
        if conversation_id:
            wait = client.genie.create_message(
                space_id=space_id,
                conversation_id=conversation_id,
                content=question,
            )
        else:
            wait = client.genie.start_conversation(
                space_id=space_id,
                content=question,
            )

        resp = wait.response
        conv_id = resp.conversation_id
        msg_id = getattr(resp, "message_id", None) or getattr(resp, "id", None)
        result["conversation_id"] = conv_id

        # 2. Poll loop
        last_status = None
        start_time = time.time()

        while time.time() - start_time < MAX_POLL_TIME:
            message = client.genie.get_message(
                space_id=space_id,
                conversation_id=conv_id,
                message_id=msg_id,
            )

            status_str = message.status.value if message.status else "UNKNOWN"
            if status_str != last_status:
                last_status = status_str
                label = STATUS_LABELS.get(status_str, status_str)
                status_placeholder.caption(f"⏳ {label}")

            # Process attachments
            if message.attachments:
                for attachment in message.attachments:
                    # SQL query — render immediately when found
                    if attachment.query and result["sql"] is None:
                        sql = attachment.query.query or ""
                        desc = attachment.query.description or ""
                        if sql:
                            result["sql"] = sql
                            result["description"] = desc
                            with sql_placeholder.expander("SQL Query", expanded=False):
                                st.code(sql, language="sql")
                            if desc:
                                description_placeholder.caption(desc)

                    # Query result data — render table as soon as data is ready
                    att_id = getattr(attachment, "attachment_id", None) or getattr(attachment, "id", None)
                    if attachment.query and att_id and result["columns"] is None:
                        try:
                            data_result = client.genie.get_message_query_result_by_attachment(
                                space_id=space_id,
                                conversation_id=conv_id,
                                message_id=msg_id,
                                attachment_id=att_id,
                            )
                            if data_result.statement_response:
                                sr = data_result.statement_response
                                if sr.manifest and sr.manifest.schema and sr.manifest.schema.columns:
                                    result["columns"] = [c.name for c in sr.manifest.schema.columns]
                                if sr.result and sr.result.data_array:
                                    result["row_count"] = len(sr.result.data_array)
                                    result["rows"] = sr.result.data_array[:MAX_RESULT_ROWS]
                                if result["columns"] and result["rows"]:
                                    df = pd.DataFrame(result["rows"], columns=result["columns"])
                                    table_placeholder.dataframe(df, use_container_width=True)
                                    if result["row_count"] > MAX_RESULT_ROWS:
                                        row_count_placeholder.caption(
                                            f"Showing {MAX_RESULT_ROWS} of {result['row_count']} rows"
                                        )
                        except Exception:
                            pass

                    # Text attachment — render immediately
                    if attachment.text and attachment.text.content and result["text"] is None:
                        result["text"] = attachment.text.content
                        text_placeholder.markdown(result["text"])

                    # Suggested questions
                    if hasattr(attachment, "suggested_questions") and attachment.suggested_questions:
                        if hasattr(attachment.suggested_questions, "questions"):
                            qs = [q for q in attachment.suggested_questions.questions if q]
                            if qs:
                                result["suggestions"] = qs

            # Terminal states
            if status_str in ("COMPLETED", "FAILED", "CANCELLED"):
                if status_str == "FAILED":
                    error_msg = message.error if hasattr(message, "error") and message.error else "Query failed"
                    result["error"] = str(error_msg)
                    error_placeholder.error(result["error"])
                status_placeholder.empty()
                return result

            time.sleep(POLL_INTERVAL)

        # Timeout
        result["error"] = "Request timed out after 5 minutes"
        status_placeholder.empty()
        error_placeholder.error(result["error"])

    except Exception as e:
        result["error"] = str(e)
        status_placeholder.empty()
        error_placeholder.error(result["error"])

    return result


# ── Render a single assistant message from result dict ───────────────────────

def render_result(result: dict):
    """Render Genie result components inside an already-open chat_message."""
    if result.get("error"):
        st.error(result["error"])
        return

    if result.get("sql"):
        with st.expander("SQL Query", expanded=False):
            st.code(result["sql"], language="sql")
        if result.get("description"):
            st.caption(result["description"])

    if result.get("columns") and result.get("rows"):
        import pandas as pd
        df = pd.DataFrame(result["rows"], columns=result["columns"])
        st.dataframe(df, use_container_width=True)
        if result["row_count"] > MAX_RESULT_ROWS:
            st.caption(f"Showing {MAX_RESULT_ROWS} of {result['row_count']} rows")

    if result.get("text"):
        st.markdown(result["text"])


# ── Page config & session state ──────────────────────────────────────────────

st.set_page_config(page_title="Genie Chat", page_icon="🧞", layout="wide")
st.title("Genie Chat")

if "messages" not in st.session_state:
    st.session_state.messages = []
if "conversation_id" not in st.session_state:
    st.session_state.conversation_id = None

space_id = GENIE_SPACE_ID
if not space_id:
    st.error("Set `GENIE_SPACE_ID` in your environment or `.env` file.")
    st.stop()


# ── Render chat history ─────────────────────────────────────────────────────

for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        if msg["role"] == "user":
            st.markdown(msg["content"])
        else:
            render_result(msg["content"])


# ── Suggested questions as pill buttons ──────────────────────────────────────

def _submit_question(q: str):
    """Callback for suggestion buttons — sets pending question in session state."""
    st.session_state._pending_question = q


if st.session_state.messages:
    last = st.session_state.messages[-1]
    if last["role"] == "assistant" and last["content"].get("suggestions"):
        cols = st.columns(len(last["content"]["suggestions"]))
        for i, q in enumerate(last["content"]["suggestions"]):
            cols[i].button(q, key=f"suggest_{i}", on_click=_submit_question, args=(q,))


# ── Chat input ───────────────────────────────────────────────────────────────

user_input = st.chat_input("Ask a question...")
pending = st.session_state.pop("_pending_question", None)
question = pending or user_input

if question:
    # Show user message
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    # Call Genie
    with st.chat_message("assistant"):
        client = get_client()
        result = poll_genie(client, space_id, question, st.session_state.conversation_id)

        # Update conversation ID for follow-ups
        if result.get("conversation_id"):
            st.session_state.conversation_id = result["conversation_id"]

    st.session_state.messages.append({"role": "assistant", "content": result})
    st.rerun()
