import streamlit as st
import requests
import pandas as pd
import io
import json
from datetime import datetime

# API endpoint configuration
API_URL = "http://api:8000"

st.set_page_config(page_title="Prediction App", page_icon="🔮", layout="wide")

st.title("🔮 Prediction Application")

# Create tabs for different functionalities
tab1, tab2 = st.tabs(["📊 Make Prediction", "📜 View History"])

with tab1:
    st.header("Upload Data for Prediction")
    
    # Option to select data source
    data_source = st.radio(
        "Select data source:",
        ["Upload CSV File", "Enter URL", "Manual Input"]
    )
    
    df = None
    
    if data_source == "Upload CSV File":
        uploaded_file = st.file_uploader("Choose a CSV file", type=['csv'])
        
        if uploaded_file is not None:
            try:
                df = pd.read_csv(uploaded_file)
                st.success("File uploaded successfully!")
                st.write("Preview of uploaded data:")
                st.dataframe(df.head())
            except Exception as e:
                st.error(f"Error reading file: {str(e)}")
    
    elif data_source == "Enter URL":
        url = st.text_input("Enter CSV file URL:")
        
        if url:
            try:
                df = pd.read_csv(url)
                st.success("Data loaded from URL successfully!")
                st.write("Preview of loaded data:")
                st.dataframe(df.head())
            except Exception as e:
                st.error(f"Error loading data from URL: {str(e)}")
    
    elif data_source == "Manual Input":
        st.write("Enter data manually (JSON format):")
        manual_data = st.text_area(
            "Data (JSON)",
            value='{"feature1": 10, "feature2": 20, "feature3": 30}',
            height=150
        )
        
        if manual_data:
            try:
                data_dict = json.loads(manual_data)
                df = pd.DataFrame([data_dict])
                st.success("Manual data parsed successfully!")
                st.write("Preview of data:")
                st.dataframe(df)
            except Exception as e:
                st.error(f"Error parsing JSON: {str(e)}")
    
    # Model name input
    model_name = st.text_input("Model Name (optional)", value="default_model")
    
    # Predict button
    if st.button("🎯 Predict!", type="primary", disabled=(df is None)):
        if df is not None:
            with st.spinner("Making prediction..."):
                try:
                    # Convert dataframe to dict (first row if multiple rows)
                    data_dict = df.iloc[0].to_dict()
                    
                    # Call API
                    response = requests.post(
                        f"{API_URL}/predict",
                        json={
                            "data": data_dict,
                            "model_name": model_name
                        }
                    )
                    
                    if response.status_code == 200:
                        result = response.json()
                        st.success("✅ Prediction successful!")
                        
                        # Display results
                        col1, col2, col3 = st.columns(3)
                        with col1:
                            st.metric("Prediction ID", result['id'])
                        with col2:
                            st.metric("Prediction Value", f"{result['prediction']:.4f}")
                        with col3:
                            st.metric("Model", result['model_name'])
                        
                        st.write("Input Data:")
                        st.json(result['data'])
                        
                        st.write(f"Created at: {result['created_at']}")
                    else:
                        st.error(f"Prediction failed: {response.text}")
                        
                except Exception as e:
                    st.error(f"Error making prediction: {str(e)}")

with tab2:
    st.header("View Old Predictions")
    
    # Refresh button
    col1, col2 = st.columns([1, 4])
    with col1:
        refresh = st.button("🔄 Refresh")
    with col2:
        limit = st.number_input("Number of records to display", min_value=1, max_value=1000, value=100)
    
    # Fetch and display old predictions
    if st.button("📊 Load Predictions") or refresh:
        with st.spinner("Loading predictions..."):
            try:
                response = requests.get(f"{API_URL}/list_old?limit={limit}")
                
                if response.status_code == 200:
                    predictions = response.json()
                    
                    if predictions:
                        st.success(f"✅ Loaded {len(predictions)} predictions")
                        
                        # Convert to dataframe for display
                        display_data = []
                        for pred in predictions:
                            display_data.append({
                                "ID": pred['id'],
                                "Prediction": pred['prediction'],
                                "Model": pred['model_name'],
                                "Created At": pred['created_at'],
                                "Data": str(pred['data'])
                            })
                        
                        df_predictions = pd.DataFrame(display_data)
                        st.dataframe(df_predictions, use_container_width=True)
                        
                        # Show detailed view for selected prediction
                        st.subheader("Detailed View")
                        selected_id = st.selectbox(
                            "Select a prediction to view details:",
                            options=[p['id'] for p in predictions]
                        )
                        
                        selected_pred = next((p for p in predictions if p['id'] == selected_id), None)
                        if selected_pred:
                            col1, col2 = st.columns(2)
                            with col1:
                                st.write("**Prediction Details:**")
                                st.write(f"ID: {selected_pred['id']}")
                                st.write(f"Prediction: {selected_pred['prediction']:.4f}")
                                st.write(f"Model: {selected_pred['model_name']}")
                                st.write(f"Created: {selected_pred['created_at']}")
                            with col2:
                                st.write("**Input Data:**")
                                st.json(selected_pred['data'])
                    else:
                        st.info("No predictions found in the database.")
                else:
                    st.error(f"Failed to load predictions: {response.text}")
                    
            except Exception as e:
                st.error(f"Error loading predictions: {str(e)}")

# Sidebar with API health check
with st.sidebar:
    st.header("System Status")
    
    if st.button("Check API Health"):
        try:
            response = requests.get(f"{API_URL}/health")
            if response.status_code == 200:
                health = response.json()
                if health['status'] == 'healthy':
                    st.success("✅ API is healthy")
                    st.write(f"Database: {health.get('database', 'unknown')}")
                else:
                    st.warning("⚠️ API is unhealthy")
            else:
                st.error("❌ API is not responding")
        except Exception as e:
            st.error(f"❌ Cannot reach API: {str(e)}")
    
    st.markdown("---")
    st.write("**About:**")
    st.write("This application allows you to upload data and get predictions using a machine learning model.")
    st.write("All predictions are stored in a PostgreSQL database.")
