"""Strict instrument matching for the blind Track B coverage audit."""
import re
import unicodedata


def normalized(value):
    text = unicodedata.normalize("NFD", value.casefold())
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())


def oos_name_matches(label, name, containers=""):
    """Match the emitted destination only. A source snippet is not a resolved parent."""
    name = normalized(name)
    if label == "X:CartaOrganicaBHU":
        return name in {"carta organica del banco hipotecario del uruguay", "carta organica del bhu"}
    if m := re.fullmatch(r"X:TO(\d{4})-T(\d+)", label):
        year, title = m.groups()
        if name != f"texto ordenado {year}":
            return False
        return f"titulo:{title}" in normalized(containers).split("/")
    if m := re.fullmatch(r"D(\d+)/(\d{4})", label):
        number, year = m.groups()
        decree = re.fullmatch(r"decreto\s+(?:n[º°o.]?\s*)?(\d+)/(\d{2,4})", name)
        return bool(decree and decree[1] == number and decree[2] == year[-len(decree[2]):])
    if m := re.fullmatch(r"(DL|L)(\d+)", label):
        kind = r"decreto[ -]ley" if m[1] == "DL" else "ley"
        law = re.fullmatch(kind + r"\s+(?:n[º°o.]?\s*)?(\d[\d.]*)", name)
        return bool(law and law[1].replace(".", "") == m[2])
    return False
