"""Parser determinista para respuestas TOON (Token-Oriented Object Notation) del MCP de Dropi."""

import csv
import io
import json
import re
from typing import Any


def _coerce_scalar(val: str) -> Any:
    s = val.strip()
    if s == "" or s.lower() == "null":
        return None
    if s.lower() == "true":
        return True
    if s.lower() == "false":
        return False
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
        return s[1:-1]
    if re.fullmatch(r"-?\d+", s):
        try:
            return int(s)
        except ValueError:
            return s
    if re.fullmatch(r"-?\d+\.\d+", s):
        try:
            return float(s)
        except ValueError:
            return s
    return s


def _parse_csv_row(line: str) -> list[Any]:
    reader = csv.reader(io.StringIO(line.strip()))
    for row in reader:
        return [_coerce_scalar(cell) for cell in row]
    return []


def parse_toon_tabular(text: str, section_prefix: str = "items") -> list[dict[str, Any]]:
    """Extrae filas de bloques tipo `items[N]{col1,col2}:`."""
    lines = text.splitlines()
    pattern = re.compile(rf"^\s*{re.escape(section_prefix)}\[\d+\]\{{([^}}]+)\}}:\s*$")
    rows: list[dict[str, Any]] = []
    i = 0
    while i < len(lines):
        m = pattern.match(lines[i])
        if m:
            cols = [c.strip() for c in m.group(1).split(",")]
            base_indent = len(lines[i]) - len(lines[i].lstrip())
            i += 1
            while i < len(lines):
                line = lines[i]
                if not line.strip():
                    i += 1
                    continue
                indent = len(line) - len(line.lstrip())
                if indent <= base_indent:
                    break
                vals = _parse_csv_row(line)
                if vals:
                    row_dict = {cols[idx]: (vals[idx] if idx < len(vals) else None) for idx in range(len(cols))}
                    rows.append(row_dict)
                i += 1
            continue
        i += 1
    return rows


def parse_toon_products(text: str) -> list[dict[str, Any]]:
    """Parsea la salida TOON de `list_products` incluyendo variaciones, categorías y galería."""
    stripped = text.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            data = json.loads(stripped)
            if isinstance(data, list):
                return data
            if isinstance(data, dict):
                return data.get("items") or data.get("products") or data.get("data") or []
        except Exception:
            pass

    tabular = parse_toon_tabular(text, "items")
    if tabular:
        return tabular

    products: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if re.match(r"^\s{2}-\s+id:\s*", line):
            if current is not None:
                products.append(current)
            current = {"categories": [], "gallery": [], "variations": []}
            _, val = line.split(":", 1)
            current["id"] = _coerce_scalar(val)
            i += 1
            continue

        if current is None:
            i += 1
            continue

        # Categorías inline: `    categories[2]: Hogar,Tecnologia`
        m_cat = re.match(r"^\s{4}categories\[\d+\]:\s*(.*)$", line)
        if m_cat:
            raw_cats = m_cat.group(1).strip()
            current["categories"] = [c.strip() for c in raw_cats.split(",") if c.strip()] if raw_cats else []
            i += 1
            continue

        # Galería: `    gallery[1]{urlS3}:`
        m_gal = re.match(r"^\s{4}gallery\[\d+\]\{([^}]+)\}:\s*$", line)
        if m_gal:
            i += 1
            while i < len(lines) and (len(lines[i]) - len(lines[i].lstrip())) >= 6:
                u = _coerce_scalar(lines[i].strip())
                if u:
                    current["gallery"].append(str(u))
                i += 1
            continue

        # Variaciones: `    variations[3]:`
        m_var = re.match(r"^\s{4}variations\[\d+\]:\s*$", line)
        if m_var:
            i += 1
            cur_var: dict[str, Any] | None = None
            while i < len(lines):
                vline = lines[i]
                indent = len(vline) - len(vline.lstrip())
                if indent < 6 and vline.strip():
                    break
                if re.match(r"^\s{6}-\s+", vline):
                    if cur_var:
                        current["variations"].append(cur_var)
                    cur_var = {}
                    kv = vline.strip()[2:]
                    if ":" in kv:
                        k, v = kv.split(":", 1)
                        cur_var[k.strip()] = _coerce_scalar(v)
                elif cur_var is not None and indent >= 8 and ":" in vline and not vline.strip().startswith("attributes"):
                    k, v = vline.strip().split(":", 1)
                    cur_var[k.strip()] = _coerce_scalar(v)
                i += 1
            if cur_var:
                current["variations"].append(cur_var)
            continue

        # Campo simple de nivel producto (`    key: value`)
        m_kv = re.match(r"^\s{4}([A-Za-z0-9_]+):\s*(.*)$", line)
        if m_kv:
            k, v = m_kv.group(1), m_kv.group(2)
            current[k] = _coerce_scalar(v)

        i += 1

    if current is not None:
        products.append(current)
    return products


def parse_toon_key_values(text: str) -> dict[str, Any]:
    """Parsea pares `key: value` simples (ej. `get_customer_fingerprint_profile`)."""
    stripped = text.strip()
    if stripped.startswith("{"):
        try:
            data = json.loads(stripped)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    out: dict[str, Any] = {}
    for line in text.splitlines():
        if ":" in line and not line.strip().startswith("-"):
            k, v = line.split(":", 1)
            key = k.strip()
            if key and not "[" in key:
                out[key] = _coerce_scalar(v)
    return out


def parse_toon_quotes(text: str) -> list[dict[str, Any]]:
    """Parsea la respuesta de `quote_shipping` (JSON, TOON tabular o TOON lista)."""
    stripped = text.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            data = json.loads(stripped)
            if isinstance(data, list):
                return data
            if isinstance(data, dict):
                return data.get("carriers") or data.get("quotes") or data.get("items") or data.get("data") or []
        except Exception:
            pass

    for prefix in ("carriers", "items", "quotes", "data"):
        tab = parse_toon_tabular(text, prefix)
        if tab:
            return tab

    # Lista tipo `- carrier: SERVIENTREGA`
    quotes: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("- "):
            if cur:
                quotes.append(cur)
            cur = {}
            rest = s[2:]
            if ":" in rest:
                k, v = rest.split(":", 1)
                cur[k.strip()] = _coerce_scalar(v)
        elif cur is not None and ":" in s and not s.endswith(":"):
            k, v = s.split(":", 1)
            cur[k.strip()] = _coerce_scalar(v)
    if cur:
        quotes.append(cur)
    return quotes
