import os
import requests
import pandas as pd
import streamlit as st
from typing import Optional

# Configuration
API_URL = os.getenv("API_URL", "http://localhost:8000")

st.set_page_config(
    page_title="Smart Prediction Platform",
    page_icon="🔮",
    layout="wide"
)

st.markdown("""
<style>
.block-container {
    padding-top: 2rem;
}
.stButton>button {
    border-radius: 8px;
    height: 3em;
}
</style>
""", unsafe_allow_html=True)


# ── Utility Functions ──────────────────────────────────────────────────────────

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

        response = requests.get(
            f"{API_URL}/players",
            params=params,
            timeout=5
        )
        if response.status_code == 200:
            return response.json()
        return []
    except requests.RequestException:
        return []


def call_prediction_api(features: list) -> Optional[dict]:
    """
    Calls POST /predict once per record and collects all results.
    The endpoint accepts a single prediction object, so for batch we
    iterate and aggregate.
    """
    results = []

    for feature in features:
        try:
            response = requests.post(
                f"{API_URL}/predict",
                json=feature,
                timeout=10
            )
            if response.status_code == 200:
                results.append(response.json())
            else:
                try:
                    error_detail = response.json()
                    message = error_detail.get("detail", response.text)
                except Exception:
                    message = response.text
                st.error(
                    f"Prediction failed for scorer '{feature.get('scorer', '?')}' "
                    f"({response.status_code}): {message}"
                )
                return None
        except requests.ConnectionError:
            st.error(
                "Unable to connect to prediction service. Is the API running?"
            )
            return None
        except requests.Timeout:
            st.error(
                "Request timed out. The prediction service took too long to respond."
            )
            return None
        except requests.RequestException as e:
            st.error(f"An unexpected error occurred: {str(e)}")
            return None

    return {"predictions": results} if results else None


def fetch_past_predictions(scorer: Optional[str], limit: int) -> list:
    try:
        params = {"limit": limit}
        if scorer:
            params["scorer"] = scorer

        response = requests.get(
            f"{API_URL}/predict/history",
            params=params,
            timeout=5
        )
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
        st.error(
            "Unable to connect to prediction service. Is the API running?"
        )
        return []
    except requests.Timeout:
        st.error(
            "Request timed out. The prediction service took too long to respond."
        )
        return []
    except requests.RequestException as e:
        st.error(f"An unexpected error occurred: {str(e)}")
        return []


def display_prediction_results(result: dict, input_df: pd.DataFrame):
    """Render prediction summary, results table, and charts."""
    st.success("Prediction successful!")

    predictions_df = pd.DataFrame(result["predictions"])

    # Expand the nested probabilities dict into separate columns
    if "probabilities" in predictions_df.columns:
        prob_expanded = predictions_df["probabilities"].apply(pd.Series)
        predictions_df = pd.concat(
            [predictions_df.drop(columns=["probabilities"]), prob_expanded],
            axis=1
        )

    # Merge input features alongside predictions
    predictions_df = pd.concat(
        [input_df.reset_index(drop=True), predictions_df.reset_index(drop=True)],
        axis=1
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
        label_counts.index[0] if not label_counts.empty else "N/A"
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

    st.dataframe(display_df, use_container_width=True, height=500)

    st.download_button(
        label="⬇ Download Full Results CSV",
        data=predictions_df.to_csv(index=False),
        file_name="predictions.csv",
        mime="text/csv"
    )

    # DISTRIBUTION CHARTS
    st.markdown("## 📊 Distribution Analysis")

    colA, colB = st.columns(2)

    with colA:
        st.markdown("### Predicted Goal Window")
        label_chart_data = (
            predictions_df["predicted_label"]
            .value_counts()
            .reindex(["Early (0-30)", "Mid (31-60)", "Late (61-90)", "Extra Time (90+)"])
            .dropna()
        )
        st.bar_chart(label_chart_data, use_container_width=True)

    with colB:
        st.markdown("### Confidence Distribution")
        st.bar_chart(predictions_df["confidence"], use_container_width=True)


# ── Sidebar ────────────────────────────────────────────────────────────────────

with st.sidebar:
    st.markdown("## 🧭 Navigation")
    page = st.radio("Go to", ["📊 Make Prediction", "📜 Past Predictions"])

    st.markdown("---")
    st.markdown("## 🔍 System Status")

    if check_api_health():
        st.success("API is healthy")
    else:
        st.error("API not reachable")

    st.markdown("---")
    st.caption("Built with FastAPI • Streamlit • PostgreSQL")


# ── Page 1: Make Prediction ────────────────────────────────────────────────────

if page == "📊 Make Prediction":

    st.markdown("## 📊 Make a Prediction")
    st.markdown(
        "Predict which time window a player is most likely to score in: "
        "Early (0–30), Mid (31–60), Late (61–90), or Extra Time (90+)."
    )

    method = st.radio(
        "Choose input method:",
        ["📝 Single Prediction (Form)", "📁 Batch Prediction (CSV Upload)"],
        horizontal=True
    )

    # ── Single Prediction Form ─────────────────────────────────────────────
    if method == "📝 Single Prediction (Form)":

        with st.form("single_prediction_form"):
            col1, col2, col3 = st.columns(3)

            with col1:
                scorer = st.text_input(
                    "Scorer",
                    placeholder="e.g. Cristiano Ronaldo"
                )
            with col2:
                team = st.text_input(
                    "Team",
                    placeholder="e.g. Portugal"
                )
            with col3:
                opponent = st.text_input(
                    "Opponent",
                    placeholder="e.g. Spain"
                )

            submitted = st.form_submit_button("🚀 Run Prediction", type="primary")

        if submitted:
            if not scorer or not team or not opponent:
                st.warning(
                    "Please fill in all fields: Scorer, Team, and Opponent."
                )
            else:
                input_df = pd.DataFrame([{
                    "scorer": scorer,
                    "team": team,
                    "opponent": opponent
                }])

                with st.spinner("Generating prediction..."):
                    features = input_df.to_dict(orient="records")
                    result = call_prediction_api(features)

                if result:
                    display_prediction_results(result, input_df)

    # ── Batch Prediction Upload ────────────────────────────────────────────
    elif method == "📁 Batch Prediction (CSV Upload)":

        st.info(
            "Upload a CSV with columns: `scorer`, `team`, `opponent`. "
            "Player and team names must match those in the training dataset."
        )

        uploaded_file = st.file_uploader("Upload CSV file", type=["csv"])

        if uploaded_file:
            try:
                preview_df = pd.read_csv(uploaded_file, nrows=5000)

                required_cols = {"scorer", "team", "opponent"}
                if not required_cols.issubset(preview_df.columns):
                    st.error(
                        f"CSV must contain the following columns: "
                        f"{', '.join(f'`{c}`' for c in required_cols)}."
                    )
                else:
                    st.success("File uploaded successfully.")
                    st.info(
                        "Previewing first 5,000 rows. "
                        "Full dataset will be used for prediction."
                    )
                    st.dataframe(preview_df, use_container_width=True, height=400)

                    # Load full dataset for prediction
                    uploaded_file.seek(0)
                    input_df = pd.read_csv(uploaded_file)

                    if st.button("🚀 Run Prediction", type="primary"):
                        with st.spinner(
                            f"Generating predictions for "
                            f"{len(input_df):,} records..."
                        ):
                            features = input_df.to_dict(orient="records")
                            result = call_prediction_api(features)

                        if result:
                            display_prediction_results(result, input_df)

            except Exception:
                st.error("Invalid CSV format. Please check the file.")


# ── Page 2: Past Predictions ───────────────────────────────────────────────────

elif page == "📜 Past Predictions":

    st.markdown("## 📜 Past Predictions")

    col1, col2 = st.columns(2)

    with col1:
        st.markdown("#### 🔍 Search Player")
        player_search = st.text_input(
            "Search by player name",
            placeholder="e.g. Ronaldo",
            label_visibility="collapsed"
        )

        # Fetch matching players from /players as the user types
        selected_scorer = None
        if player_search:
            players = fetch_players(search=player_search, limit=50)

            if players:
                players_df = pd.DataFrame(players)

                st.dataframe(players_df, use_container_width=True, height=220)

                scorer_options = ["— Show all —"] + players_df["scorer"].tolist()
                chosen = st.selectbox("Filter history by player", scorer_options)
                selected_scorer = None if chosen == "— Show all —" else chosen
            else:
                st.info("No players found matching your search.")

    with col2:
        st.markdown("#### 📋 Options")
        limit = st.number_input(
            "Max records to return",
            min_value=1,
            max_value=100,
            value=20
        )

    if st.button("📊 Load Predictions"):
        with st.spinner("Fetching data..."):
            data = fetch_past_predictions(
                scorer=selected_scorer,
                limit=limit
            )

            if data:
                df_history = pd.DataFrame(data)

                # Expand probabilities dict into columns for readability
                if "probabilities" in df_history.columns:
                    prob_expanded = df_history["probabilities"].apply(pd.Series)
                    df_history = pd.concat(
                        [df_history.drop(columns=["probabilities"]), prob_expanded],
                        axis=1
                    )

                st.dataframe(df_history, use_container_width=True)

                st.markdown("### 🔎 View Details")
                selected_id = st.selectbox(
                    "Select Prediction ID",
                    df_history["prediction_id"]
                )

                selected_row = df_history[
                    df_history["prediction_id"] == selected_id
                ]

                if not selected_row.empty:
                    st.json(selected_row.to_dict(orient="records")[0])

            else:
                st.info("No predictions found for the selected filters.")