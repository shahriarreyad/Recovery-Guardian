"""Read an uploaded dataset and build its profile (columns, types, missing, duplicates)."""
import pandas as pd

from src.database.errors import AppError

MISSING_TOKENS = {"", "na", "n/a", "null", "none", "nan", "-"}


def read_dataframe(path, detected_type, encoding=None, delimiter=None, sheet=None, max_rows=None):
    """Everything is read as text so values such as '00123' are not altered."""
    try:
        if detected_type == "CSV":
            df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding=encoding or "utf-8",
                             sep=delimiter or ",", nrows=max_rows, skipinitialspace=True)
        else:
            df = pd.read_excel(path, dtype=str, keep_default_na=False, sheet_name=sheet or 0,
                               nrows=max_rows, engine="openpyxl")
    except Exception as exc:
        raise AppError("UNREADABLE_DATASET", f"The dataset could not be read: {type(exc).__name__}", 422)
    df.columns = [str(c).strip() for c in df.columns]
    df = df.fillna("")
    return df


def sheet_names(path):
    try:
        return pd.ExcelFile(path, engine="openpyxl").sheet_names
    except Exception:
        return []


def _is_missing(v):
    return str(v).strip().lower() in MISSING_TOKENS


def infer_type(values):
    vals = [str(v).strip() for v in values if not _is_missing(v)]
    if not vals:
        return "empty", 0.0
    sample = vals[:2000]
    num = pd.to_numeric(pd.Series(sample), errors="coerce")
    num_ratio = float(num.notna().mean())
    if num_ratio >= 0.95:
        ints = num.dropna()
        return ("integer" if (ints == ints.round()).all() else "decimal"), num_ratio
    dates = pd.to_datetime(pd.Series(sample), errors="coerce", format="mixed")
    date_ratio = float(dates.notna().mean())
    if date_ratio >= 0.95:
        return "date", date_ratio
    return "text", 1.0


def profile(df):
    columns = []
    for col in df.columns:
        series = df[col]
        missing = int(series.map(_is_missing).sum())
        dtype, ratio = infer_type(series.tolist())
        non_missing = [v for v in series.tolist() if not _is_missing(v)]
        columns.append({
            "name": col, "inferred_type": dtype, "type_confidence": round(ratio, 2),
            "missing": missing, "missing_pct": round(100.0 * missing / max(1, len(series)), 1),
            "unique": int(series.nunique()), "sample": [str(v)[:40] for v in non_missing[:3]],
        })
    dup_cols = [c for c in df.columns if list(df.columns).count(c) > 1]
    blank_headers = [c for c in df.columns if c == "" or c.lower().startswith("unnamed:")]
    return {
        "total_rows": int(len(df)), "total_columns": int(len(df.columns)),
        "duplicate_rows": int(df.duplicated().sum()),
        "columns": columns,
        "warnings": ([f"Duplicate column names: {', '.join(set(dup_cols))}"] if dup_cols else [])
                    + (["Some columns have no header name"] if blank_headers else []),
        "first_rows": df.head(10).to_dict(orient="records"),
    }
