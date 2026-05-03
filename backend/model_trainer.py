"""
model_trainer.py
================
PhishGuard - Phishing URL Detection Tool
-----------------------------------------
Trains a Random Forest Classifier on the dataset.csv file,
prints full classification metrics, and saves the trained
model to phishguard_model.pkl using joblib.

Usage:
    python model_trainer.py

Author: PhishGuard Team
"""

import sys
from pathlib import Path
import pandas as pd
import numpy as np

from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split, cross_val_score
from sklearn.metrics import (
    accuracy_score, precision_score, recall_score,
    f1_score, classification_report, confusion_matrix,
)
import joblib

try:
    from .config import DATASET_PATH, MODEL_PATH
    from .feature_extractor import extract_features
except ImportError:
    from config import DATASET_PATH, MODEL_PATH
    from feature_extractor import extract_features

# ─────────────────────────────────────────────────────────────────────────────
# CONSTANTS
# ─────────────────────────────────────────────────────────────────────────────

RANDOM_STATE  = 42
TEST_SIZE     = 0.20          # 80 / 20 train-test split
N_ESTIMATORS  = 200           # number of trees in the forest


# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def load_and_featurise(dataset_path: str) -> tuple:
    """
    Load the CSV dataset and extract features for every URL.

    Args:
        dataset_path (str): Path to the dataset CSV file.

    Returns:
        tuple: (X: pd.DataFrame, y: pd.Series)
               X holds feature columns, y holds labels (0/1).

    Raises:
        FileNotFoundError: If the dataset file does not exist.
        ValueError: If required columns are missing.
    """
    dataset_path = Path(dataset_path)
    if not dataset_path.exists():
        raise FileNotFoundError(
            f"Dataset not found at '{dataset_path}'.\n"
            "Run dataset_generator.py first to create it."
        )

    df = pd.read_csv(dataset_path)

    # Validate expected columns
    if "url" not in df.columns or "label" not in df.columns:
        raise ValueError("Dataset must contain 'url' and 'label' columns.")

    # Drop rows with missing URL or label values
    df.dropna(subset=["url", "label"], inplace=True)
    df["label"] = df["label"].astype(int)

    print(f"[i] Loaded {len(df)} rows from '{dataset_path}'")
    print(f"    Legitimate : {(df['label'] == 0).sum()}")
    print(f"    Phishing   : {(df['label'] == 1).sum()}")
    print("\n[i] Extracting features (this may take a moment)…")

    records = []
    for idx, row in df.iterrows():
        try:
            feats = extract_features(str(row["url"]))
            feats["label"] = int(row["label"])
            records.append(feats)
        except Exception as exc:
            # Skip rows that raise unexpected errors
            print(f"    [!] Skipping row {idx}: {exc}")

    feature_df = pd.DataFrame(records)
    X = feature_df.drop(columns=["label"])
    y = feature_df["label"]

    print(f"[✓] Feature extraction complete – {len(X)} usable samples, "
          f"{X.shape[1]} features each.\n")
    return X, y


def train_model(X: pd.DataFrame, y: pd.Series) -> tuple:
    """
    Split data and train a Random Forest Classifier.

    Args:
        X (pd.DataFrame): Feature matrix.
        y (pd.Series): Target labels.

    Returns:
        tuple: (trained_model, X_test, y_test)
    """
    X_train, X_test, y_train, y_test = train_test_split(
        X, y,
        test_size    = TEST_SIZE,
        random_state = RANDOM_STATE,
        stratify     = y,          # keep class ratio balanced
    )

    print(f"[i] Training set : {len(X_train)} samples")
    print(f"[i] Test set     : {len(X_test)} samples")
    print(f"\n[i] Training Random Forest ({N_ESTIMATORS} trees)…")

    model = RandomForestClassifier(
        n_estimators = N_ESTIMATORS,
        max_depth    = None,        # grow full trees – RF handles overfitting
        random_state = RANDOM_STATE,
        n_jobs       = -1,          # use all available CPU cores
        class_weight = "balanced",  # handle slight class imbalance
    )
    model.fit(X_train, y_train)
    print("[✓] Model training complete.\n")
    return model, X_test, y_test


def evaluate_model(model, X_test: pd.DataFrame, y_test: pd.Series) -> None:
    """
    Print accuracy, precision, recall, F1-score and confusion matrix.

    Args:
        model: Trained scikit-learn model.
        X_test  (pd.DataFrame): Test features.
        y_test  (pd.Series)   : True test labels.
    """
    y_pred = model.predict(X_test)

    acc  = accuracy_score (y_test, y_pred)
    prec = precision_score(y_test, y_pred)
    rec  = recall_score   (y_test, y_pred)
    f1   = f1_score       (y_test, y_pred)

    print("=" * 50)
    print("  MODEL EVALUATION REPORT")
    print("=" * 50)
    print(f"  Accuracy  : {acc  * 100:.2f} %")
    print(f"  Precision : {prec * 100:.2f} %")
    print(f"  Recall    : {rec  * 100:.2f} %")
    print(f"  F1-Score  : {f1   * 100:.2f} %")
    print("-" * 50)
    print("\nClassification Report:")
    print(classification_report(y_test, y_pred,
                                target_names=["Legitimate", "Phishing"]))
    print("Confusion Matrix:")
    cm = confusion_matrix(y_test, y_pred)
    print(f"  True Negative  (TN): {cm[0][0]}  |  False Positive (FP): {cm[0][1]}")
    print(f"  False Negative (FN): {cm[1][0]}  |  True Positive  (TP): {cm[1][1]}")
    print("=" * 50)

    # 5-fold cross-validation on full dataset (quick sanity check)
    X_full = pd.concat([X_test])   # only on test split here for speed
    cv_scores = cross_val_score(model, X_full, y_test, cv=min(5, len(X_full)), scoring="f1")
    print(f"\n  Cross-Val F1 (test portion, 5-fold): "
          f"{cv_scores.mean():.4f} ± {cv_scores.std():.4f}\n")


def print_feature_importance(model, feature_names: list) -> None:
    """
    Print the top features ranked by importance.

    Args:
        model: Trained Random Forest model.
        feature_names (list): List of feature column names.
    """
    importances = model.feature_importances_
    ranked = sorted(zip(feature_names, importances),
                    key=lambda x: x[1], reverse=True)
    print("Feature Importances (ranked):")
    for i, (name, score) in enumerate(ranked, 1):
        bar = "█" * int(score * 50)
        print(f"  {i:2}. {name:30s} {score:.4f}  {bar}")
    print()


def save_model(model, path: str) -> None:
    """
    Serialise the trained model to disk using joblib.

    Args:
        model: Trained scikit-learn model.
        path (str): Output file path (e.g. 'phishguard_model.pkl').
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, path)
    size_kb = path.stat().st_size / 1024
    print(f"[✓] Model saved to '{path}' ({size_kb:.1f} KB)")


# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────

def main():
    """End-to-end training pipeline."""
    print("\n" + "=" * 50)
    print("  PhishGuard – Model Training")
    print("=" * 50 + "\n")

    try:
        # 1. Load + featurise
        X, y = load_and_featurise(DATASET_PATH)

        # 2. Train
        model, X_test, y_test = train_model(X, y)

        # 3. Evaluate
        evaluate_model(model, X_test, y_test)

        # 4. Show feature importance
        print_feature_importance(model, list(X.columns))

        # 5. Save model
        save_model(model, MODEL_PATH)

        print("\n[✓] Training pipeline finished successfully!")

    except FileNotFoundError as exc:
        print(f"\n[✗] {exc}")
        sys.exit(1)
    except Exception as exc:
        print(f"\n[✗] Unexpected error: {exc}")
        raise


if __name__ == "__main__":
    main()
