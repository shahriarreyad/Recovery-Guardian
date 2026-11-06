"""Explicit bind types for executemany() so None values and fractional
seconds are handled correctly (TIMESTAMP keeps microseconds)."""
import oracledb

from src.database import table_registry as reg


def input_sizes(table, cols):
    specs = reg.TABLES[table]["columns"]
    out = []
    for col in cols:
        t = specs[col]["type"]
        if t in ("int", "float"):
            out.append(oracledb.DB_TYPE_NUMBER)
        elif t == "date":
            out.append(oracledb.DB_TYPE_DATE)
        elif t == "timestamp":
            out.append(oracledb.DB_TYPE_TIMESTAMP)
        elif t == "json":
            out.append(oracledb.DB_TYPE_CLOB)
        elif t == "enum":
            out.append(40)
        else:
            out.append(specs[col].get("max_len") or 4000)
    return out
