"""Multi-cafe Excel workbook validation and normalization for menu ingestion."""
from decimal import Decimal, InvalidOperation
from pathlib import Path
import pandas as pd
from app.services.diet_inference import find_missing_allergen_warnings
from app.services.menu_service import calculate_content_hash

CAFE_COLUMNS = {"cafe_id", "cafe_name", "tagline", "cuisine", "location"}
# Optional Cafe sheet columns.
CAFE_INFO_COLUMNS = (
    "opening_hours", "wifi", "parking", "restroom", "charging_points", "seating", "payment_methods",
)
MENU_COLUMNS = {"cafe_id", "cafe_name", "name", "description", "price", "category", "allergens", "is_available", "url"}


def _is_missing(val) -> bool:
    return pd.isna(val) or (isinstance(val, str) and not val.strip())


def _req_text(val, field: str) -> str:
    if _is_missing(val):
        raise ValueError(f"{field} is required")
    return str(val).strip()


def _opt_text(val) -> str | None:
    return None if _is_missing(val) else str(val).strip()


def _parse_price(val) -> Decimal:
    try:
        price = Decimal(str(val))
    except (InvalidOperation, ValueError):
        raise ValueError("Invalid price")
    if not price.is_finite() or price <= 0:
        raise ValueError("Price must be a number above 0")
    return price


def _parse_bool(val, field: str = "is_available") -> bool:
    if isinstance(val, bool):
        return val
    norm = str(val).strip().lower()
    if norm in {"true", "1", "yes"}:
        return True
    if norm in {"false", "0", "no"}:
        return False
    raise ValueError(f"{field} must be a boolean")


def _parse_allergens(val) -> list[str] | None:
    # Blank allergens means "not specified" (NULL), never "allergen free".
    if _is_missing(val):
        return None
    items = [p.strip().lower() for p in str(val).split(",") if p.strip()]
    return items or None


def _parse_cafe_info(row) -> dict | None:
    info = {}
    for column in CAFE_INFO_COLUMNS:
        value = row.get(column)
        # A blank cell means "not listed", so the bot sends the customer to staff.
        if value is None or _is_missing(value):
            continue
        info[column] = _parse_bool(value, column) if column == "wifi" else str(value).strip()
    return info or None


def parse_cafe_workbook(path: Path) -> tuple[dict, list[dict], list[str]]:
    """Parse and validate Cafe and Menu sheets; raises ValueError with file/row errors."""
    fname = path.name
    cafe_df = pd.read_excel(path, sheet_name="Cafe")
    menu_df = pd.read_excel(path, sheet_name="Menu")
    errors: list[str] = []

    if missing := CAFE_COLUMNS - set(cafe_df.columns):
        raise ValueError(f"{fname} [Cafe]: missing columns {sorted(missing)}")
    if missing := MENU_COLUMNS - set(menu_df.columns):
        raise ValueError(f"{fname} [Menu]: missing columns {sorted(missing)}")
    if len(cafe_df) != 1:
        raise ValueError(f"{fname} [Cafe]: expected exactly 1 cafe row, found {len(cafe_df)}")

    crow = cafe_df.iloc[0]
    try:
        info = _parse_cafe_info(crow)
    except ValueError as exc:
        raise ValueError(f"{fname} [Cafe]: {exc}")
    cafe = {
        "cafe_id": _req_text(crow["cafe_id"], "cafe_id"),
        "name": _req_text(crow["cafe_name"], "cafe_name"),
        "tagline": _opt_text(crow["tagline"]),
        "cuisine": _opt_text(crow["cuisine"]),
        "location": _opt_text(crow["location"]),
        "info": info,
    }

    items: list[dict] = []
    warnings: list[str] = []
    seen: set[str] = set()
    for idx, row in menu_df.iterrows():
        row_num = idx + 2
        try:
            row_cafe_id = _req_text(row["cafe_id"], "cafe_id")
            if row_cafe_id != cafe["cafe_id"]:
                raise ValueError(f"cafe_id '{row_cafe_id}' does not match Cafe sheet '{cafe['cafe_id']}'")
            name = _req_text(row["name"], "name")
            if name.casefold() in seen:
                raise ValueError(f"Duplicate item name '{name}'")
            seen.add(name.casefold())

            allergens = _parse_allergens(row["allergens"])
            description = _req_text(row["description"], "description")
            category = _opt_text(row["category"])
            item = {
                "cafe_id": cafe["cafe_id"],
                "name": name,
                "description": description,
                "price": _parse_price(row["price"]),
                "category": category,
                "allergens": allergens,
                "is_available": _parse_bool(row["is_available"]),
                "image_url": _opt_text(row["url"]),
            }
            item["content_hash"] = calculate_content_hash(item)
            missing_alg = find_missing_allergen_warnings(description, allergens)
            item["allergen_warnings"] = missing_alg
            if missing_alg:
                warnings.append(f"{fname} row {row_num} ({name}): description mentions {missing_alg} missing from allergens")
            items.append(item)
        except (ValueError, TypeError) as exc:
            errors.append(f"{fname} row {row_num}: {exc}")

    if errors:
        raise ValueError("\n".join(errors))
    return cafe, items, warnings
