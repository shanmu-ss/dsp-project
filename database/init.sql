-- Create predictions table
CREATE TABLE IF NOT EXISTS predictions (
    id SERIAL PRIMARY KEY,
    data TEXT NOT NULL,
    prediction FLOAT NOT NULL,
    model_name VARCHAR(255) DEFAULT 'default_model',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Create index on created_at for faster sorting
CREATE INDEX IF NOT EXISTS idx_predictions_created_at ON predictions(created_at DESC);

-- Create index on model_name for faster filtering
CREATE INDEX IF NOT EXISTS idx_predictions_model_name ON predictions(model_name);
