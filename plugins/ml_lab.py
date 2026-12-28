import numpy as np
import pandas as pd
import streamlit as st
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.model_selection import KFold, StratifiedKFold, cross_val_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OrdinalEncoder


def _detect_task(y: pd.Series) -> str:
    if y.dtype == "object" or str(y.dtype) == "category" or y.nunique() <= 15:
        return "classification"
    return "regression"


def _build_pipeline(X: pd.DataFrame, task: str) -> Pipeline:
    num_cols = X.select_dtypes(include=[np.number]).columns.tolist()
    cat_cols = [c for c in X.columns if c not in num_cols]

    transformers = []
    if num_cols:
        transformers.append(("num", SimpleImputer(strategy="median"), num_cols))
    if cat_cols:
        transformers.append(
            (
                "cat",
                Pipeline(
                    [
                        ("imp", SimpleImputer(strategy="most_frequent")),
                        (
                            "enc",
                            OrdinalEncoder(
                                handle_unknown="use_encoded_value",
                                unknown_value=-1,
                            ),
                        ),
                    ]
                ),
                cat_cols,
            )
        )

    pre = ColumnTransformer(transformers=transformers, remainder="drop")
    model = (
        RandomForestClassifier(n_estimators=120, random_state=42, n_jobs=-1)
        if task == "classification"
        else RandomForestRegressor(n_estimators=120, random_state=42, n_jobs=-1)
    )
    return Pipeline([("pre", pre), ("model", model)])


def _run_leakage_checks(df: pd.DataFrame, target_col: str) -> dict:
    findings = {
        "duplicates": int(df.duplicated().sum()),
        "high_missing": [],
        "constant_cols": [],
        "id_like_cols": [],
        "high_corr_target": [],
    }
    feature_cols = [c for c in df.columns if c != target_col]
    n_rows = max(1, len(df))

    for col in feature_cols:
        miss_pct = df[col].isna().mean() * 100
        if miss_pct > 40:
            findings["high_missing"].append(f"`{col}` ({miss_pct:.1f}% missing)")
        if df[col].nunique(dropna=True) <= 1:
            findings["constant_cols"].append(f"`{col}`")
        if df[col].nunique(dropna=True) / n_rows > 0.98 and ("id" in col.lower() or df[col].dtype == "object"):
            findings["id_like_cols"].append(f"`{col}`")

    if pd.api.types.is_numeric_dtype(df[target_col]):
        num_feats = df[feature_cols].select_dtypes(include=[np.number])
        for col in num_feats.columns:
            corr = df[col].corr(df[target_col])
            if pd.notna(corr) and abs(corr) >= 0.95:
                findings["high_corr_target"].append(f"`{col}` (r = {corr:.3f})")

    return findings


def render_ml_lab():
    st.subheader("🧪 ML Stress-Test Lab")
    st.caption("Upload a CSV dataset to run leakage checks, 5-fold CV stability, and noise perturbation.")

    uploaded = st.file_uploader("Upload CSV Dataset", type=["csv"], key="ml_lab_csv")
    if uploaded is None:
        st.info("Drop any tabular CSV file above to start stress-testing.")
        return

    df = pd.read_csv(uploaded)
    c1, c2, c3 = st.columns(3)
    c1.metric("Rows", f"{df.shape[0]:,}")
    c2.metric("Columns", f"{df.shape[1]:,}")
    c3.metric("Missing Cells", f"{int(df.isna().sum().sum()):,}")

    with st.expander("Preview Data (first 5 rows)"):
        st.dataframe(df.head(), use_container_width=True)

    st.divider()
    target_col = st.selectbox("Select Target Column", options=df.columns.tolist(), index=len(df.columns) - 1)
    detected_task = _detect_task(df[target_col])
    task = st.radio(
        "Problem Type",
        options=["regression", "classification"],
        index=0 if detected_task == "regression" else 1,
        horizontal=True,
    )
    noise_pct = st.slider("Noise Perturbation Level (% of feature std dev)", 1, 20, 5)
    max_rows = st.slider("Max rows for quick CV (subsamples larger files)", 500, 10000, min(3000, max(500, len(df))))

    if st.button("🚀 Run Full Stress Test", key="btn_run_ml_lab"):
        # -------- 1. Leakage & Health Checks --------
        st.markdown("### 1. Leakage & Data Health Check")
        checks = _run_leakage_checks(df, target_col)

        if checks["duplicates"] > 0:
            st.warning(f"Found **{checks['duplicates']:,}** exact duplicate rows (can inflate CV if split across folds).")
        else:
            st.success("No exact duplicate rows detected.")

        if checks["high_corr_target"]:
            st.error(f"**Potential Target Leakage:** {', '.join(checks['high_corr_target'])}")
        else:
            st.success("No numeric feature has |correlation| ≥ 0.95 with the target.")

        if checks["high_missing"]:
            st.warning(f"**High Missingness (>40%):** {', '.join(checks['high_missing'])}")
        if checks["constant_cols"]:
            st.warning(f"**Constant Columns (zero signal):** {', '.join(checks['constant_cols'])}")
        if checks["id_like_cols"]:
            st.info(f"**Possible ID Columns to drop:** {', '.join(checks['id_like_cols'])}")

        # -------- 2. 5-Fold CV Stability --------
        st.markdown("### 2. Baseline 5-Fold CV Stability")
        work_df = df.dropna(subset=[target_col]).copy()
        if len(work_df) > max_rows:
            work_df = work_df.sample(n=max_rows, random_state=42)

        X = work_df.drop(columns=[target_col])
        y = work_df[target_col]
        pipe = _build_pipeline(X, task)

        with st.spinner("Running 5-fold cross-validation..."):
            if task == "classification":
                cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
                scores = cross_val_score(pipe, X, y, cv=cv, scoring="accuracy")
                metric_name = "Accuracy"
                clean_mean, clean_std = scores.mean(), scores.std()
            else:
                cv = KFold(n_splits=5, shuffle=True, random_state=42)
                scores = -cross_val_score(pipe, X, y, cv=cv, scoring="neg_root_mean_squared_error")
                metric_name = "RMSE"
                clean_mean, clean_std = scores.mean(), scores.std()

        m1, m2 = st.columns(2)
        m1.metric(f"Clean CV {metric_name}", f"{clean_mean:.4f}")
        m2.metric("Fold Std Dev", f"±{clean_std:.4f}")
        st.caption(f"Per-fold scores: `{[round(float(s), 4) for s in scores]}`")

        # -------- 3. Noise Perturbation Stress Test --------
        st.markdown("### 3. Noise Perturbation Test")
        rng = np.random.default_rng(42)
        X_noisy = X.copy()
        num_cols = X_noisy.select_dtypes(include=[np.number]).columns.tolist()

        if not num_cols:
            st.info("No numeric feature columns found to inject Gaussian noise.")
        else:
            scale = noise_pct / 100.0
            for col in num_cols:
                std = X_noisy[col].std()
                if pd.notna(std) and std > 0:
                    X_noisy[col] = X_noisy[col] + rng.normal(0, std * scale, size=len(X_noisy))

            with st.spinner(f"Re-running CV with {noise_pct}% Gaussian noise..."):
                if task == "classification":
                    noisy_scores = cross_val_score(pipe, X_noisy, y, cv=cv, scoring="accuracy")
                    noisy_mean = noisy_scores.mean()
                    delta = noisy_mean - clean_mean
                    st.metric(f"Noisy CV {metric_name} ({noise_pct}% noise)", f"{noisy_mean:.4f}", delta=f"{delta:+.4f}")
                else:
                    noisy_scores = -cross_val_score(pipe, X_noisy, y, cv=cv, scoring="neg_root_mean_squared_error")
                    noisy_mean = noisy_scores.mean()
                    pct_change = ((noisy_mean - clean_mean) / max(1e-9, clean_mean)) * 100
                    st.metric(
                        f"Noisy CV {metric_name} ({noise_pct}% noise)",
                        f"{noisy_mean:.4f}",
                        delta=f"{pct_change:+.1f}% error",
                        delta_color="inverse",
                    )