import os
import requests
import pandas as pd
import streamlit as st
from datetime import datetime
from typing import Optional
# ==============To be removed =================
import numpy as np
# ==============To be removed =================

# Configuration
API_URL = os.getenv("API_URL", "http://localhost:8000")
# ==============To be removed =================
USE_MOCK = True
# ==============To be removed =================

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

# ==============To be removed =================
def mock_predict(features: list) -> dict:
    df = pd.DataFrame(features)

    probabilities = np.random.uniform(0.2, 0.9, size=len(df))
    predictions = (probabilities > 0.5).astype(int)

    response = {
        "model_version": "mock-1.0",
        "predictions": []
    }

    for i in range(len(df)):
        response["predictions"].append({
            "prediction_id": i + 1,
            "prediction": int(predictions[i]),
            "probability": round(float(probabilities[i]), 3),
            "source": "webapp",
            "created_at": datetime.now().isoformat()
        })

    return response
# ==============To be removed =================

# Utility Functions
def check_api_health() -> bool:
    try:
        response = requests.get(f"{API_URL}/health", timeout=3)
        return response.status_code == 200
    except requests.RequestException:
        return False


def call_prediction_api(features: list) -> Optional[dict]:
    # ==============To be removed =================
    if USE_MOCK:
        return mock_predict(features)
    # ==============To be removed =================
    
    try:
        response = requests.post(
            f"{API_URL}/predict",
            json={"features": features},
            timeout=10
        )
        if response.status_code == 200:
            return response.json()
        else:
            st.error("Prediction failed. Please try again.")
            return None
    except requests.RequestException:
        st.error("Unable to connect to prediction service.")
        return None


def fetch_past_predictions(source: str):
    # ==============To be removed =================
    if USE_MOCK:
        return mock_predict([{"dummy": 1} for _ in range(150)])["predictions"]
    # ==============To be removed =================

    try:
        response = requests.get(
            f"{API_URL}/past-predictions",
            params={"source": source},
            timeout=5
        )
        if response.status_code == 200:
            return response.json()
        else:
            st.error("Could not retrieve predictions.")
            return []
    except requests.RequestException:
        st.error("API connection error.")
        return []


# Sidebar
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


# Make New Predictions
if page == "📊 Make Prediction":

    st.markdown("## 📊 Make a Prediction")
    st.markdown(
        "Use the form below for single predictions or upload a CSV file "
        "for batch predictions."
    )

    method = st.radio(
        "Choose input method:",
        ["📁 Batch Prediction (CSV Upload)", "📝 Single Prediction (Form)"],
        horizontal=True
    )

    df = None
    
    # Batch Prediction Upload
    if method == "📁 Batch Prediction (CSV Upload)":

        uploaded_file = st.file_uploader(
            "Upload a CSV file containing inference data (no labels).",
            type=["csv"]
        )

        if uploaded_file:
            try:
                # Load only preview rows first
                preview_df = pd.read_csv(uploaded_file, nrows=5000)

                st.success("File uploaded successfully.")

                st.info(
                    "Previewing first 5,000 rows. "
                    "Full dataset will be used for prediction."
                )

                st.dataframe(
                    preview_df,
                    use_container_width=True,
                    height=400
                )

                # Now load full dataset AFTER preview rendering
                uploaded_file.seek(0)
                df = pd.read_csv(uploaded_file)

            except Exception:
                st.error("Invalid CSV format. Please check the file.")

    # Single Prediction Form
    elif method == "📝 Single Prediction (Form)":

        with st.form("single_prediction_form"):
            col1, col2, col3 = st.columns(3)

            with col1:
                feature1 = st.number_input("Feature 1", value=10.0)
            with col2:
                feature2 = st.number_input("Feature 2", value=20.0)
            with col3:
                feature3 = st.number_input("Feature 3", value=30.0)

            submitted = st.form_submit_button("🎯 Generate Prediction")

        if submitted:
            df = pd.DataFrame([{
                "feature1": feature1,
                "feature2": feature2,
                "feature3": feature3
            }])

    # Execute Prediction
    if df is not None:

        if st.button("🚀 Run Prediction", type="primary"):
            with st.spinner("Generating predictions..."):

                features = df.to_dict(orient="records")
                result = call_prediction_api(features)

                if result:
                    st.success("Prediction successful!")
                    predictions_df = pd.DataFrame(result["predictions"])
                    
                    # RISK SEGMENTATION
                    def categorize_risk(prob):
                        if prob < 0.3:
                            return "🟢 Low Risk"
                        elif prob < 0.5:
                            return "🟡 Moderate Risk"
                        elif prob < 0.7:
                            return "🟠 High Risk"
                        else:
                            return "🔴 Critical Risk"

                    predictions_df["risk_segment"] = (
                        predictions_df["probability"]
                        .apply(categorize_risk)
                    )
                    
                    # MINI ANALYTICS SUMMARY
                    st.markdown("## 📊 Prediction Summary")

                    total_records = len(predictions_df)
                    avg_probability = predictions_df["probability"].mean()

                    high_risk = (predictions_df["prediction"] == 1).sum()
                    low_risk = (predictions_df["prediction"] == 0).sum()

                    high_risk_pct = round((high_risk / total_records) * 100, 1)
                    low_risk_pct = round((low_risk / total_records) * 100, 1)

                    col1, col2, col3, col4 = st.columns(4)

                    col1.metric("Total Records", total_records)
                    col2.metric("High Risk (%)", f"{high_risk_pct}%")
                    col3.metric("Low Risk (%)", f"{low_risk_pct}%")
                    col4.metric("Avg Probability", round(avg_probability, 3))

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

                    st.dataframe(
                        display_df,
                        use_container_width=True,
                        height=500
                    )

                    st.download_button(
                        label="⬇ Download Full Results CSV",
                        data=predictions_df.to_csv(index=False),
                        file_name="predictions.csv",
                        mime="text/csv"
                    )
                    
                    # ===============================
                    # DISTRIBUTION CHARTS
                    # ===============================

                    # st.markdown("## 📊 Distribution Analysis")
                    
                    # colA, colB = st.columns(2)

                    # # 1. Risk Class Distribution
                    # with colA:
                    #     st.markdown("### Risk Class Distribution")
                        
                    #     class_counts = predictions_df["prediction"].value_counts().sort_index()
                        
                    #     st.bar_chart(class_counts)

                    # 2. Probability Distribution
                    # with colB:
                    #     st.markdown("### Risk Segmentation")

                    #     segment_counts = (
                    #         predictions_df["risk_segment"]
                    #         .value_counts()
                    #         .reindex([
                    #             "🟢 Low Risk",
                    #             "🟡 Moderate Risk",
                    #             "🟠 High Risk",
                    #             "🔴 Critical Risk"
                    #         ])
                    #     )

                    #     st.bar_chart(segment_counts)
                        
                    # st.markdown("""
                    # ### What This Means

                    # - 🟢 **Low Risk**: Very low probability of condition  
                    # - 🟡 **Moderate Risk**: Some indicators present  
                    # - 🟠 **High Risk**: Strong indicators detected  
                    # - 🔴 **Critical Risk**: Immediate attention recommended  

                    # This segmentation helps non-technical users quickly understand 
                    # model outcomes without interpreting raw probabilities.
                    # """)
                    # with colB:
                    #     st.markdown("### Probability Distribution")

                    #     prob_bins = pd.cut(
                    #         predictions_df["probability"],
                    #         bins=[0, 0.3, 0.5, 0.7, 1.0]
                    #     )

                    #     prob_distribution = (
                    #         prob_bins.value_counts()
                    #         .sort_index()
                    #         .reset_index()
                    #     )

                    #     prob_distribution.columns = ["Probability Range", "Count"]

                    #     # Convert interval to string so Streamlit can render it
                    #     prob_distribution["Probability Range"] = (
                    #         prob_distribution["Probability Range"].astype(str)
                    #     )

                    #     st.bar_chart(
                    #         prob_distribution.set_index("Probability Range")
                    #     )


# Page 2 — Past Predictions
elif page == "📜 Past Predictions":

    st.markdown("## 📜 Past Predictions")

    col1, col2 = st.columns(2)

    with col1:
        source = st.selectbox(
            "Prediction Source",
            ["all", "webapp", "scheduled"]
        )

    with col2:
        limit = st.number_input(
            "Number of records",
            min_value=1,
            max_value=500,
            value=100
        )

    if st.button("📊 Load Predictions"):

        with st.spinner("Fetching data..."):
            data = fetch_past_predictions(source)

            if data:
                df_history = pd.DataFrame(data)
                df_history = df_history.head(limit)

                st.dataframe(df_history, use_container_width=True)

                st.markdown("### 🔎 View Details")
                selected_id = st.selectbox(
                    "Select prediction ID",
                    df_history["id"]
                )

                selected_row = df_history[df_history["id"] == selected_id]

                if not selected_row.empty:
                    st.json(selected_row.to_dict(orient="records")[0])

            else:
                st.info("No predictions found.")
