# Genie Chat

A conversational interface for [Databricks Genie](https://docs.databricks.com/en/genie/index.html) that lets users ask natural language questions about their data and get back SQL queries, results, and explanations in real time.

![Streamlit](https://img.shields.io/badge/Streamlit-1.44+-red) ![Databricks](https://img.shields.io/badge/Databricks-App-orange)

## Features

- **Live status updates** — real-time polling feedback as Genie processes your question (reading schemas, generating SQL, running queries)
- **SQL display** — collapsible SQL blocks with natural language descriptions
- **Result tables** — interactive dataframes with row counts
- **Markdown rendering** — rich text formatting in Genie's explanations
- **Suggested questions** — clickable pill buttons for deeper exploration
- **Multi-turn conversations** — context-aware follow-ups within the same conversation

## Architecture

A single `app.py` replaces both the React frontend and FastAPI backend:

- `st.chat_input` / `st.chat_message` for chat UI
- `st.status` for live polling updates
- `st.expander` for collapsible SQL
- `st.dataframe` for result tables
- `st.session_state` for conversation history
- Databricks SDK for Genie API polling (synchronous)

## Setup

### Prerequisites

- Python 3.10+
- [Databricks CLI](https://docs.databricks.com/en/dev-tools/cli/install.html) authenticated to your workspace
- A [Genie Space](https://docs.databricks.com/en/genie/index.html) with tables configured

### Local Development

```bash
# Install dependencies
pip install -r requirements.txt

# Configure
cp .env.example .env  # edit with your Genie Space ID and optional profile

# Run
streamlit run app.py
```

If you have multiple profiles in `~/.databrickscfg`, set `DATABRICKS_CONFIG_PROFILE` in `.env` to pick the right one.

### Deploy to Databricks Apps

1. Copy `app.yaml.example` to `app.yaml` and set your Genie Space ID
2. Deploy:

```bash
databricks apps deploy genie-chat \
  --source-code-path /Workspace/Users/<you>/genie-chat
```

## Configuration

| Variable | Description |
|----------|-------------|
| `GENIE_SPACE_ID` | Genie Space ID (required) |
| `DATABRICKS_CONFIG_PROFILE` | Databricks CLI profile for local dev (optional) |

## License

MIT
