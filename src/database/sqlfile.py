"""Split an Oracle SQL script into executable statements.

Plain statements end with ';' at the end of a line. PL/SQL blocks
(CREATE TRIGGER/PROCEDURE/..., BEGIN, DECLARE) end with a line containing '/'.
"""
import re

_PLSQL_START = re.compile(r"^(CREATE\s+(OR\s+REPLACE\s+)?(TRIGGER|PROCEDURE|FUNCTION|PACKAGE)|BEGIN|DECLARE)\b", re.I)


def split_sql(text):
    statements, buf, in_plsql = [], [], False
    for line in text.splitlines():
        s = line.strip()
        if not buf:
            if not s or s.startswith("--"):
                continue
            in_plsql = bool(_PLSQL_START.match(s))
        if in_plsql:
            if s == "/":
                statements.append("\n".join(buf).strip())
                buf, in_plsql = [], False
            else:
                buf.append(line)
            continue
        if s.startswith("--"):
            continue
        buf.append(line)
        if s.endswith(";"):
            statements.append("\n".join(buf).strip().rstrip(";").strip())
            buf = []
    if buf:
        statements.append("\n".join(buf).strip().rstrip(";").strip())
    return [st for st in statements if st]
