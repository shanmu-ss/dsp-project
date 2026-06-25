import os
import requests
import pandas as pd
import streamlit as st
import altair as alt
from typing import Optional

# ── Sentry error tracking ─────────────────────────────────────────
if os.environ.get("SENTRY_DSN"):
    import sentry_sdk
    sentry_sdk.init(
        dsn=os.environ["SENTRY_DSN"],
        environment=os.environ.get("APP_ENV", "staging"),
        release=os.environ.get("APP_VERSION", "unknown"),
        traces_sample_rate=float(os.environ.get("SENTRY_TRACES_SAMPLE_RATE", "0.1")),
        send_default_pii=False,
    )

# Configuration
API_URL = os.getenv("API_URL", "http://localhost:8000")

# Chronological order of the four scoring windows — used to keep charts
# in match-timeline order (Early → Mid → Late → Extra Time).
WINDOW_ORDER = [
    "Early (0-30 min)",
    "Mid (31-60 min)",
    "Late (61-90 min)",
    "Extra Time (90+ min)",
]

st.set_page_config(
    page_title="Smart Prediction Platform", page_icon="🔮", layout="wide"
)

st.markdown(
    """
<style>
.block-container {
    padding-top: 2rem;
}
.stButton>button {
    border-radius: 8px;
    height: 3em;
}

/* ── Admin button inside sidebar ─────────────────────────────────────── */
.admin-btn {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 0.4rem;
    width: 100%;
    padding: 0.6rem 1rem;
    margin-bottom: 1rem;
    background: linear-gradient(135deg, #6366f1, #8b5cf6);
    color: white !important;
    text-decoration: none !important;
    font-size: 0.95rem;
    font-weight: 600;
    border-radius: 10px;
    box-shadow: 0 4px 14px rgba(99, 102, 241, 0.35);
    transition: all 0.2s ease;
    box-sizing: border-box;
}
.admin-btn:hover {
    transform: translateY(-1px);
    box-shadow: 0 6px 20px rgba(99, 102, 241, 0.5);
    color: white !important;
    text-decoration: none !important;
}
.admin-btn::before {
    content: "⚙️";
    font-size: 1rem;
}
</style>
""",
    unsafe_allow_html=True,
)


def check_api_health() -> bool:
    try:
        response = requests.get(f"{API_URL}/health", timeout=3)
        return response.status_code == 200
    except requests.RequestException:
        return False


def fetch_players(search: str = "", limit: int = 50) -> list:
    try:
        params = {"limit": limit}
        if search:
            params["search"] = search

        response = requests.get(f"{API_URL}/players", params=params, timeout=5)
        if response.status_code == 200:
            return response.json()
        return []
    except requests.RequestException:
        return []


def call_single_prediction(feature: dict) -> Optional[dict]:
    """
    Calls POST /predict for a single prediction.
    Returns the API response dict or None on failure.
    """
    try:
        response = requests.post(f"{API_URL}/predict", json=feature, timeout=10)
        if response.status_code == 200:
            return {"predictions": [response.json()]}
        else:
            try:
                error_detail = response.json()
                message = error_detail.get("detail", response.text)
            except Exception:
                message = response.text
            st.error(
                f"Prediction failed for scorer "
                f"'{feature.get('scorer', '?')}' "
                f"({response.status_code}): {message}"
            )
            return None
    except requests.ConnectionError:
        st.error("Unable to connect to prediction service. Is the API running?")
        return None
    except requests.Timeout:
        st.error("Request timed out. The prediction service took too long to respond.")
        return None
    except requests.RequestException as e:
        st.error(f"An unexpected error occurred: {str(e)}")
        return None


def call_batch_prediction(csv_file) -> Optional[dict]:
    """
    Uploads a CSV file to POST /batch_predict in a single request.
    Returns a dict with 'predictions' list or None on failure.
    """
    try:
        csv_file.seek(0)
        response = requests.post(
            f"{API_URL}/batch_predict",
            params={"source": "webapp"},
            files={"file": (csv_file.name, csv_file, "text/csv")},
            timeout=120,
        )
        if response.status_code == 200:
            data = response.json()
            if data.get("failed", 0) > 0:
                st.warning(
                    f"{data['failed']} out of {data['total']} rows failed. "
                    f"Check the errors below."
                )
                for err in data.get("errors", [])[:10]:
                    st.caption(f"Row {err['row']}: {err['detail']}")
            return {"predictions": data.get("predictions", [])}
        else:
            try:
                error_detail = response.json()
                message = error_detail.get("detail", response.text)
            except Exception:
                message = response.text
            st.error(f"Batch prediction failed ({response.status_code}): {message}")
            return None
    except requests.ConnectionError:
        st.error("Unable to connect to prediction service. Is the API running?")
        return None
    except requests.Timeout:
        st.error("Request timed out. The prediction service took too long to respond.")
        return None
    except requests.RequestException as e:
        st.error(f"An unexpected error occurred: {str(e)}")
        return None


def fetch_past_predictions(
    start_date: Optional[str],
    end_date: Optional[str],
    source: str,
    limit: int,
    scorer: Optional[str],
) -> list:
    try:
        params = {"limit": limit, "source": source}
        if start_date:
            params["start_date"] = start_date
        if end_date:
            params["end_date"] = end_date
        if scorer:
            params["scorer"] = scorer

        response = requests.get(f"{API_URL}/predict/history", params=params, timeout=5)
        if response.status_code == 200:
            return response.json()
        else:
            try:
                error_detail = response.json()
                message = error_detail.get("detail", response.text)
            except Exception:
                message = response.text
            st.error(
                f"Could not retrieve predictions "
                f"({response.status_code}): {message}"
            )
            return []
    except requests.ConnectionError:
        st.error("Unable to connect to prediction service. Is the API running?")
        return []
    except requests.Timeout:
        st.error(
            "Request timed out. The prediction service took too long " "to respond."
        )
        return []
    except requests.RequestException as e:
        st.error(f"An unexpected error occurred: {str(e)}")
        return []


# ── Admin: dataset ingestion helpers ──────────────────────────────────────────

def _admin_error_message(response) -> str:
    try:
        return response.json().get("detail", response.text)
    except Exception:
        return response.text


def admin_upload_csv(token: str, csv_file, trigger_dag: bool) -> Optional[dict]:
    """POST a CSV file to /admin/upload-csv. Returns the response dict or None."""
    try:
        csv_file.seek(0)
        response = requests.post(
            f"{API_URL}/admin/upload-csv",
            params={"trigger_dag": str(trigger_dag).lower()},
            files={"file": (csv_file.name, csv_file, "text/csv")},
            headers={"X-Admin-Token": token},
            timeout=120,
        )
        if response.status_code == 200:
            return response.json()
        st.error(f"Upload failed ({response.status_code}): {_admin_error_message(response)}")
        return None
    except requests.ConnectionError:
        st.error("Unable to connect to the API. Is the service running?")
        return None
    except requests.Timeout:
        st.error("Upload timed out.")
        return None
    except requests.RequestException as e:
        st.error(f"An unexpected error occurred: {str(e)}")
        return None


def admin_fetch_csv(token: str, url: str, trigger_dag: bool) -> Optional[dict]:
    """POST a URL to /admin/fetch-csv. Returns the response dict or None."""
    try:
        response = requests.post(
            f"{API_URL}/admin/fetch-csv",
            json={"url": url, "trigger_dag": trigger_dag},
            headers={"X-Admin-Token": token},
            timeout=120,
        )
        if response.status_code == 200:
            return response.json()
        st.error(f"Fetch failed ({response.status_code}): {_admin_error_message(response)}")
        return None
    except requests.ConnectionError:
        st.error("Unable to connect to the API. Is the service running?")
        return None
    except requests.Timeout:
        st.error("Fetch timed out.")
        return None
    except requests.RequestException as e:
        st.error(f"An unexpected error occurred: {str(e)}")
        return None


def admin_ingestion_status(token: str, limit: int = 10) -> Optional[list]:
    """GET /admin/ingestion-status. Returns a list of recent runs or None on auth error."""
    try:
        response = requests.get(
            f"{API_URL}/admin/ingestion-status",
            params={"limit": limit},
            headers={"X-Admin-Token": token},
            timeout=10,
        )
        if response.status_code == 200:
            return response.json()
        st.error(f"Could not load ingestion status ({response.status_code}): {_admin_error_message(response)}")
        return None
    except requests.RequestException:
        st.error("Unable to connect to the API. Is the service running?")
        return None


def display_prediction_results(result: dict, input_df: pd.DataFrame):
    """Render prediction summary, results table, and charts."""
    st.success("Prediction successful!")

    predictions_df = pd.DataFrame(result["predictions"])

    # Expand the nested probabilities dict into separate columns
    prob_cols: list = []
    if "probabilities" in predictions_df.columns:
        prob_expanded = predictions_df["probabilities"].apply(pd.Series)
        prob_cols = list(prob_expanded.columns)
        predictions_df = pd.concat(
            [predictions_df.drop(columns=["probabilities"]), prob_expanded], axis=1
        )

    # Merge input features alongside predictions (drop cols already in API response)
    extra_cols = input_df.columns.difference(predictions_df.columns)
    predictions_df = pd.concat(
        [
            input_df[extra_cols].reset_index(drop=True),
            predictions_df.reset_index(drop=True),
        ],
        axis=1,
    )

    # MINI ANALYTICS SUMMARY
    st.markdown("## 📊 Prediction Summary")

    total_records = len(predictions_df)
    avg_confidence = predictions_df["confidence"].mean()
    label_counts = predictions_df["predicted_label"].value_counts()

    col1, col2, col3 = st.columns(3)
    col1.metric("Total Records", total_records)
    col2.metric("Avg Confidence", round(avg_confidence, 3))
    col3.metric(
        "Most Predicted Window",
        label_counts.index[0] if not label_counts.empty else "N/A",
    )

    # VISUALISATION
    if prob_cols:
        ordered_windows = [w for w in WINDOW_ORDER if w in prob_cols]
        # fall back to whatever probability columns exist if labels don't match
        if not ordered_windows:
            ordered_windows = prob_cols

        if len(predictions_df) == 1:
            # Single prediction → probability across the four time windows
            st.markdown("### 🎯 Confidence across time windows")
            row = predictions_df.iloc[0]
            chart_data = pd.DataFrame(
                {
                    "Time Window": ordered_windows,
                    "Probability": [float(row[w]) for w in ordered_windows],
                }
            )
            predicted_label = row.get("predicted_label")
            single_chart = (
                alt.Chart(chart_data)
                .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
                .encode(
                    x=alt.X(
                        "Probability:Q",
                        scale=alt.Scale(domain=[0, 1]),
                        axis=alt.Axis(format="%"),
                    ),
                    y=alt.Y("Time Window:N", sort=ordered_windows, title=None),
                    color=alt.condition(
                        alt.datum["Time Window"] == predicted_label,
                        alt.value("#6366f1"),
                        alt.value("#cbd5e1"),
                    ),
                    tooltip=[
                        alt.Tooltip("Time Window:N", title="Window"),
                        alt.Tooltip("Probability:Q", format=".1%"),
                    ],
                )
                .properties(height=200)
            )
            st.altair_chart(single_chart, use_container_width=True)
            st.caption(
                "How likely the player is to score in each window. "
                "The highlighted bar is the model's prediction."
            )
        else:
            # Batch → distribution of predicted windows across all rows
            st.markdown("### 📊 Predicted window distribution")
            counts = (
                predictions_df["predicted_label"]
                .value_counts()
                .reindex(ordered_windows, fill_value=0)
            )
            chart_data = pd.DataFrame(
                {"Time Window": ordered_windows, "Predictions": counts.values}
            )
            batch_chart = (
                alt.Chart(chart_data)
                .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                .encode(
                    x=alt.X("Time Window:N", sort=ordered_windows, title=None),
                    y=alt.Y("Predictions:Q", title="Number of predictions"),
                    color=alt.Color(
                        "Time Window:N",
                        sort=ordered_windows,
                        legend=None,
                        scale=alt.Scale(scheme="blues"),
                    ),
                    tooltip=[
                        alt.Tooltip("Time Window:N", title="Window"),
                        alt.Tooltip("Predictions:Q"),
                    ],
                )
                .properties(height=300)
            )
            st.altair_chart(batch_chart, use_container_width=True)
            st.caption(
                "How the model's predictions spread across match windows — "
                "goals tend to cluster in the Mid/Late phases of a match."
            )

    # RESULTS TABLE
    st.markdown("### 📈 Results")
    MAX_DISPLAY_ROWS = 5000

    if len(predictions_df) > MAX_DISPLAY_ROWS:
        st.info(
            f"Displaying first {MAX_DISPLAY_ROWS:,} rows "
            f"out of {len(predictions_df):,} total records."
        )
        display_df = predictions_df.head(MAX_DISPLAY_ROWS)
    else:
        display_df = predictions_df

    # Size the table to its contents (one tidy row for a single prediction;
    # capped so large batches stay scrollable instead of pushing the page down).
    table_height = min(len(display_df) * 35 + 38, 500)
    st.dataframe(display_df, use_container_width=True, height=table_height)

    st.download_button(
        label="⬇ Download Full Results CSV",
        data=predictions_df.to_csv(index=False),
        file_name="predictions.csv",
        mime="text/csv",
    )


def call_prediction_api(features: list) -> Optional[dict]:
    """
    Calls POST /predict for each feature dict in the list.
    Returns {"predictions": [...]} or None on failure.
    """
    try:
        predictions = []
        for feature in features:
            response = requests.post(f"{API_URL}/predict", json=feature, timeout=10)
            if response.status_code == 200:
                predictions.append(response.json())
            else:
                try:
                    error_detail = response.json()
                    message = error_detail.get("detail", response.text)
                except Exception:
                    message = response.text
                st.error(
                    f"Prediction failed for scorer "
                    f"'{feature.get('scorer', '?')}' "
                    f"({response.status_code}): {message}"
                )
                return None
        return {"predictions": predictions}
    except requests.ConnectionError:
        st.error("Unable to connect to prediction service. Is the API running?")
        return None
    except requests.Timeout:
        st.error("Request timed out. The prediction service took too long to respond.")
        return None
    except requests.RequestException as e:
        st.error(f"An unexpected error occurred: {str(e)}")
        return None


with st.sidebar:
    st.markdown('<a href="/admin" class="admin-btn">Admin</a>', unsafe_allow_html=True)
    st.markdown("## Goal Scorer Prediction")
    page = st.radio(
        "Go to",
        ["📊 Make Prediction", "📜 Past Predictions", "📤 Data Upload"],
    )

    st.markdown("---")
    st.markdown("## 🔍 System Status")

    if check_api_health():
        st.success("API is healthy")
    else:
        st.error("API not reachable")

    st.markdown("---")
    st.caption("Built with FastAPI • Streamlit • PostgreSQL")


if page == "📊 Make Prediction":

    st.markdown("## Make a Prediction")
    st.markdown(
        "Predict which time window a player is most likely to score in: "
        "Early (0–30), Mid (31–60), Late (61–90), or Extra Time (90+)."
    )

    method = st.radio(
        "Choose input method:",
        ["📝 Single Prediction", "📁 Batch Prediction (CSV Upload)"],
        horizontal=True,
    )

    if method == "📝 Single Prediction":

        with st.form("single_prediction_form"):
            col1, col2, col3 = st.columns(3)

            with col1:
                scorer = st.text_input("Scorer", placeholder="e.g. Cristiano Ronaldo")
            with col2:
                team = st.text_input("Team", placeholder="e.g. Portugal")
            with col3:
                opponent = st.text_input("Opponent", placeholder="e.g. Spain")

            submitted = st.form_submit_button("🚀 Run Prediction", type="primary")

        if submitted:
            if not scorer or not team or not opponent:
                st.warning("Please fill in all fields: Scorer, Team, and Opponent.")
            else:
                input_df = pd.DataFrame(
                    [{"scorer": scorer, "team": team, "opponent": opponent}]
                )

                with st.spinner("Generating prediction..."):
                    feature = input_df.to_dict(orient="records")[0]
                    result = call_single_prediction(feature)

                if result:
                    display_prediction_results(result, input_df)

    elif method == "📁 Batch Prediction (CSV Upload)":

        st.info(
            "Upload a CSV with columns: `scorer`, `team`, `opponent`. "
            "Player and team names must match those in the training dataset."
        )

        uploaded_file = st.file_uploader("Upload CSV file", type=["csv"])

        if uploaded_file:
            try:
                preview_df = pd.read_csv(uploaded_file, nrows=5000)

                required_cols = {"scorer", "team"}
                if not required_cols.issubset(preview_df.columns):
                    st.error(
                        "CSV must contain the following columns: "
                        f"{', '.join(f'`{c}`' for c in required_cols)}."
                    )
                else:
                    st.success("File uploaded successfully.")
                    st.info(
                        "Previewing first 5,000 rows. "
                        "Full dataset will be used for prediction."
                    )
                    st.dataframe(preview_df, use_container_width=True, height=400)

                    # Load full dataset for display
                    uploaded_file.seek(0)
                    input_df = pd.read_csv(uploaded_file)

                    if st.button("🚀 Run Prediction", type="primary"):
                        with st.spinner(
                            f"Uploading and predicting " f"{len(input_df):,} records..."
                        ):
                            result = call_batch_prediction(uploaded_file)

                        if result:
                            display_prediction_results(result, input_df)

            except Exception:
                st.error("Invalid CSV format. Please check the file.")


elif page == "📜 Past Predictions":

    st.markdown("## Past Predictions")
    st.markdown("Filter past predictions by date range, source, and player name.")

    col1, col2, col3, col4 = st.columns([2, 2, 2, 1])

    with col1:
        start_date = st.date_input("Start Date", value=None)

    with col2:
        end_date = st.date_input("End Date", value=None)

    with col3:
        source = st.selectbox("Prediction Source", ["all", "webapp", "scheduled"])

    with col4:
        limit = st.number_input(
            "Limit",
            min_value=1,
            max_value=1000,
            value=100,
            help="Max records to return (default 100, max 1000)",
        )

    # Validate date range if both are provided
    date_error = False
    if start_date and end_date and start_date > end_date:
        st.error("Start date must be before or equal to end date.")
        date_error = True

    st.markdown("---")
    st.markdown("#### 🔍 Filter by Player (optional)")

    player_search = st.text_input(
        "Search player name",
        placeholder="e.g. Ronaldo — type to find matching players",
        label_visibility="collapsed",
    )

    # The typed name filters predictions directly. The API matches it partially
    # and case-insensitively (ilike "%name%"), so "Julen" already returns only
    # Julen Guerrero's predictions — no extra selection step required.
    selected_scorer = player_search.strip() or None

    if player_search:
        players = fetch_players(search=player_search, limit=50)

        if players:
            players_df = pd.DataFrame(players)
            st.caption(
                "Matching players (for reference). Your typed name is used as the "
                "filter; optionally narrow to one exact player below."
            )
            st.dataframe(players_df, use_container_width=True, height=200)

            scorer_options = ["— Use typed name —"] + players_df["scorer"].tolist()
            chosen = st.selectbox(
                "Narrow to an exact player (optional)", scorer_options
            )
            if chosen != "— Use typed name —":
                selected_scorer = chosen
        else:
            st.info(
                "No matching players in the stats list — the typed name will "
                "still be used to filter the predictions below."
            )

    st.markdown("---")

    if st.button("📊 Load Predictions", type="primary", disabled=date_error):
        with st.spinner("Fetching data..."):
            data = fetch_past_predictions(
                start_date=f"{start_date.isoformat()}T00:00:00" if start_date else None,
                end_date=f"{end_date.isoformat()}T23:59:59" if end_date else None,
                source=source,
                limit=limit,
                scorer=selected_scorer,
            )

            if data:
                df_history = pd.DataFrame(data)

                # Expand probabilities dict into columns for readability
                if "probabilities" in df_history.columns:
                    prob_expanded = df_history["probabilities"].apply(pd.Series)
                    df_history = pd.concat(
                        [df_history.drop(columns=["probabilities"]), prob_expanded],
                        axis=1,
                    )

                st.dataframe(df_history, use_container_width=True)

            else:
                st.info("No predictions found for the selected filters.")


elif page == "📤 Data Upload":

    st.markdown("## Data Upload & Ingestion")
    st.markdown(
        "Add new goalscorers data to the platform. Files are validated, saved to "
        "the ingestion folder, and processed by the Airflow **ingestion DAG** "
        "(Great Expectations data-quality checks → good/bad split → statistics)."
    )

    st.info(
        "Required columns: `date`, `home_team`, `away_team`, `team`, `scorer`, "
        "`minute`, `own_goal`, `penalty`. Max size 10 MB."
    )

    admin_token = st.text_input(
        "Admin token",
        type="password",
        help="Required to authorize ingestion. Set on the server via ADMIN_TOKEN.",
    )

    trigger_dag = st.checkbox(
        "Trigger ingestion DAG immediately",
        value=True,
        help="If unchecked, the scheduled run (every minute) will pick the file up.",
    )

    def _render_upload_result(result: dict):
        st.success(result.get("message", "Done."))
        c1, c2, c3 = st.columns(3)
        c1.metric("Rows", f"{result.get('rows', 0):,}")
        c2.metric("Saved as", result.get("filename", "—"))
        c3.metric("DAG triggered", "Yes" if result.get("dag_triggered") else "No")

    method = st.radio(
        "Choose a source:",
        ["📁 Upload File", "🔗 Fetch from URL"],
        horizontal=True,
    )

    if method == "📁 Upload File":
        uploaded_file = st.file_uploader("Upload goalscorers CSV", type=["csv"])

        if uploaded_file is not None:
            try:
                preview_df = pd.read_csv(uploaded_file, nrows=20)
                st.dataframe(preview_df, use_container_width=True, height=250)
                uploaded_file.seek(0)
            except Exception:
                st.warning("Could not preview the file, but you can still submit it.")

            if st.button("🚀 Upload & Ingest", type="primary"):
                if not admin_token:
                    st.warning("Please enter the admin token.")
                else:
                    with st.spinner("Uploading and queuing for ingestion..."):
                        result = admin_upload_csv(admin_token, uploaded_file, trigger_dag)
                    if result:
                        _render_upload_result(result)

    elif method == "🔗 Fetch from URL":
        csv_url = st.text_input(
            "Public CSV URL",
            placeholder="https://example.com/goalscorers.csv",
        )

        if st.button("🚀 Fetch & Ingest", type="primary"):
            if not admin_token:
                st.warning("Please enter the admin token.")
            elif not csv_url:
                st.warning("Please enter a CSV URL.")
            else:
                with st.spinner("Fetching and queuing for ingestion..."):
                    result = admin_fetch_csv(admin_token, csv_url, trigger_dag)
                if result:
                    _render_upload_result(result)

    st.markdown("---")
    st.markdown("### 📋 Recent Ingestion Runs")

    if st.button("🔄 Refresh status"):
        if not admin_token:
            st.warning("Please enter the admin token.")
        else:
            with st.spinner("Loading ingestion statistics..."):
                rows = admin_ingestion_status(admin_token, limit=10)
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True)
            elif rows == []:
                st.info("No ingestion runs recorded yet.")
