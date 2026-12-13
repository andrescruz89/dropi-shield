"""Utilidades de anonimización obligatoria (Regla #2 Hackatón)."""

import re


def mask_sensitive_data(text: str) -> str:
    """Enmascara teléfonos ecuatorianos/regionales conservando prefijo y últimos 2 dígitos."""
    if not text:
        return ""
    pattern = r"(?<!\d)(\+?593\s?9\d|0?9\d)((?:[\s-]?\d){6,7})(?!\d)"

    def replace_phone(match: re.Match) -> str:
        digits = re.sub(r"\D", "", match.group(2))
        last_two = digits[-2:] if len(digits) >= 2 else "**"
        return f"{match.group(1)}*****{last_two}"

    return re.sub(pattern, replace_phone, text)


def mask_name(name: str) -> str:
    """Enmascara un nombre completo dejando solo la inicial de cada palabra."""
    if not name:
        return ""
    parts = name.strip().split()
    return " ".join(f"{part[0].upper()}***" for part in parts if part)


def mask_address(address: str) -> str:
    """Oculta detalles específicos de dirección en pantalla/logs."""
    if not address:
        return ""
    clean = address.strip()
    if len(clean) <= 6:
        return "***"
    return f"{clean[:4]}***"


def mask_name_in_text(text: str, name: str) -> str:
    """Reemplaza apariciones de partes del nombre dentro de textos libres."""
    if not text or not name:
        return text or ""
    for part in name.strip().split():
        if len(part) > 1:
            text = re.sub(
                rf"(?<!\w){re.escape(part)}(?!\w)",
                f"{part[0].upper()}***",
                text,
                flags=re.IGNORECASE,
            )
    return text
