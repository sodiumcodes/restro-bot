"""Cafe-scoped semantic menu retriever.
Combines:
1. SQL hard filtering (cafe, availability, deleted items, allergens).
2. Vector similarity search using pgvector.
3. Python-based allergen verification.
4. Dietary preference filtering.
"""

import re
from decimal import Decimal
from sqlalchemy import cast, func, or_, select, text
from pgvector.sqlalchemy import HALFVEC
from app.core.config import settings
from app.database.connection import SessionLocal
from app.database.models.menu import MenuEmbedding, MenuItem
from app.llm.embeddings import EmbeddingService

# Maps commonly declared allergens to related ingredient keywords.
# This helps detect variations such as milk/dairy or gluten/wheat.
_NUT_ALIASES: set[str] = {
    "nut", "nuts", "tree nut", "tree nuts",
    "cashew", "cashews", "almond", "almonds",
    "walnut", "walnuts", "pistachio", "pistachios",
    "hazelnut", "hazelnuts", "pecan", "pecans",
    "macadamia", "macadamias",
}
_MILK_ALIASES: set[str] = {
    "milk", "dairy", "lactose", "ghee", "curd", "yogurt",
    "butter", "cream", "paneer", "cheese",
}

ALLERGEN_ALIASES: dict[str, set[str]] = {
    "nut": _NUT_ALIASES | {"peanut", "peanuts"},
    "tree nut": _NUT_ALIASES,
    "peanut": {"peanut", "peanuts", "nut", "nuts"},
    "milk": _MILK_ALIASES,
    "dairy": _MILK_ALIASES,
    "lactose": _MILK_ALIASES,
    "gluten": {"gluten", "wheat", "semolina", "rava", "maida"},
    "egg": {"egg", "eggs"},
    "soy": {"soy", "soya", "soybean", "soybeans"},
    "shellfish": {"shellfish", "prawn", "prawns", "shrimp", "shrimps", "crab", "crabs", "lobster", "lobsters"},
    "sesame": {"sesame", "tahini"},
}


def normalize_allergens(allergens: list[str]) -> list[str]:
    """
    Normalize user-declared allergens.

    Operations:
    - Split comma-separated values.
    - Remove unnecessary spaces.
    - Convert text to lowercase.
    - Generate basic singular/plural variations.
    - Expand known allergen aliases.

    Example:
        ["Milk"] -> ["milk", "dairy", "ghee", ...]

    Returns:
        Sorted list of unique allergen keywords.
    """

    tokens: set[str] = set()

    for raw in allergens:

        # Handle multiple allergens provided in one string.
        for part in str(raw).split(","):

            # Normalize the allergen text.
            clean = part.strip().casefold()
            if not clean:
                continue

            # Basic singular/plural normalization.
            singular = (
                clean[:-1]
                if clean.endswith("s") and len(clean) > 2
                else clean
            )

            # Add original, singular and plural variations.
            tokens.update({
                clean,
                singular,
                f"{singular}s"
            })

            # Expand the allergen using known aliases.
            tokens.update(
                ALLERGEN_ALIASES.get(singular, set())
            )

    return sorted(tokens)


def has_allergen_conflict(
    item_allergens: list[str] | None,
    description: str,
    user_tokens: list[str]
) -> bool:
    """
    Check whether a menu item potentially conflicts
    with the customer's declared allergens.

    Checks:
    1. The item's allergens column.
    2. The item's description.

    Returns:
        True  -> Potential allergen conflict found.
        False -> No keyword conflict detected.
    """

    # No declared allergens means no keyword check is needed.
    if not user_tokens:
        return False
    token_set = set(user_tokens)

    # Check allergens explicitly stored in the database.
    for item_alg in item_allergens or []:

        # Handle comma-separated allergen values.
        for part in str(item_alg).split(","):

            clean = part.strip().casefold()

            # Normalize singular/plural forms.
            singular = (
                clean[:-1]
                if clean.endswith("s") and len(clean) > 2
                else clean
            )

            # Check whether the database allergen matches
            # any of the customer's declared allergens.
            if clean in token_set or singular in token_set:
                return True

    # Also inspect the menu description for allergen keywords.
    desc_lower = (description or "").casefold()

    # Word-boundary matching prevents partial-word matches.
    return any(
        re.search(rf"\b{re.escape(tok)}\b", desc_lower)
        for tok in token_set
    )


def allowed_diet_labels(dietary_preference: str | None) -> set[str] | None:
    """Stored diet labels allowed for a preference, or None when nothing is filtered."""

    # Normalize the dietary preference.
    pref = (
        dietary_preference or "no-preference"
    ).strip().casefold()

    if pref in ("no-preference", ""):
        return None

    # Define which stored diet labels are allowed
    # for each customer dietary preference.
    allowed_map = {
        "veg": {"veg"},
        "egg": {"veg", "egg"},
        "non-veg": {"veg", "non_veg", "egg"},
        "non_veg": {"veg", "non_veg", "egg"},
    }

    # Reject unsupported dietary preferences.
    if pref not in allowed_map:
        raise ValueError(
            f"Unsupported dietary preference: {dietary_preference}"
        )

    return allowed_map[pref]


def filter_by_diet_label(
    items: list[dict],
    dietary_preference: str | None
) -> list[dict]:
    """
    Filter retrieved menu items according to dietary preference.

    Supported preferences:
        veg       -> Only vegetarian items.
        egg       -> Vegetarian and egg-containing items.
        non-veg   -> Vegetarian, egg and non-vegetarian items.
        no-preference -> No dietary filtering.

    Items with missing or unclear diet labels are excluded
    whenever a specific dietary preference is selected.
    """

    allowed = allowed_diet_labels(dietary_preference)

    # No preference means all retrieved items are allowed.
    if allowed is None:
        return items

    # Retain only items whose diet labels are allowed.
    return [
        it for it in items
        if it.get("diet_label") in allowed
    ]


def build_menu_filters(
    cafe_id: str,
    allergy_status: str,
    allergens: list[str]
) -> list:
    """
    Build SQL hard filters for menu retrieval.

    Hard filters:
    - Items must belong to the selected cafe.
    - Soft-deleted items must be excluded.
    - Unavailable items must be excluded.
    - Declared allergens must be excluded when applicable.

    Returns:
        List of SQLAlchemy filter expressions.
    """

    # Base filters applied to every retrieval query.
    conditions = [
        MenuItem.cafe_id == cafe_id,
        MenuItem.deleted_at.is_(None),
        MenuItem.is_available.is_(True),
    ]

    # Apply allergen exclusions if the customer
    # has explicitly declared allergies.
    if allergy_status == "has_allergies":

        # Expand allergens into normalized keywords.
        tokens = normalize_allergens(allergens)

        # Cannot perform specific allergen filtering
        # without knowing which allergens to exclude.
        if not tokens:
            raise ValueError(
                "Specific allergens are required for allergy filtering."
            )

        # Exclude items whose stored allergens or descriptions contain any allergen keyword (case-insensitive).
        # NULL allergen arrays pass the array condition and are checked via description.
        for tok in tokens:
            conditions.append(
                or_(
                    MenuItem.allergens.is_(None),
                    ~func.array_to_string(MenuItem.allergens, ",").ilike(f"%{tok}%"),
                )
            )
            conditions.append(
                ~MenuItem.description.ilike(f"%{tok}%")
            )

    # Accept the explicitly supported non-allergy states.
    elif allergy_status not in ("none", "unknown", "", None):
        raise ValueError(
            "Allergy status must be explicitly known before retrieval."
        )

    return conditions


class MenuRetriever:
    """
    Retrieves relevant menu items for a specific cafe.

    Combines SQL filtering, vector similarity search,
    allergen verification and dietary filtering.
    """

    def __init__(self, top_k: int | None = None):

        # Number of final menu items to return.
        self.top_k = top_k if top_k is not None else settings.RETRIEVAL_TOP_K

        # Initialize the embedding service.
        self.embedding_service = EmbeddingService()

    def retrieve(
        self,
        dietary_preference: str,
        allergy_status: str,
        allergens: list[str],
        query: str,
        cafe_id: str,
        max_price: Decimal | None = None,
    ) -> list[dict]:
        """
        Main retrieval pipeline.

        Steps:
        1. Validate the customer query.
        2. Generate query embedding.
        3. Validate embedding dimensions.
        4. Build SQL hard filters.
        5. Perform vector similarity search.
        6. Verify allergen conflicts.
        7. Apply dietary preference.
        8. Return top K results.
        """

        # Reject empty customer queries.
        if not query or not query.strip():
            raise ValueError("Customer query cannot be empty.")

        # Convert the customer query into an embedding vector.
        query_vector = self.embedding_service.embed_query(
            query.strip()
        )

        # Ensure the generated embedding has the expected dimension.
        if len(query_vector) != settings.EMBEDDING_DIM:
            raise ValueError(
                "Query embedding dimension does not match configured embedding dimension."
            )

        # Construct cafe, availability, deletion and allergy filters.
        filters = build_menu_filters(
            cafe_id=cafe_id,
            allergy_status=allergy_status,
            allergens=allergens
        )

        # Diet is filtered in SQL: filtering after the nearest rows are picked
        # can leave nothing even though matching dishes exist.
        diet_labels = allowed_diet_labels(dietary_preference)
        if diet_labels is not None:
            filters.append(MenuItem.diet_label.in_(diet_labels))

        # Set for "something cheaper": only dishes strictly below this price.
        if max_price is not None:
            filters.append(MenuItem.price < max_price)

        # Cast stored embeddings to half-precision vectors.
        # This allows cosine distance calculation using HALFVEC.
        half_embedding = cast(
            MenuEmbedding.embedding,
            HALFVEC(settings.EMBEDDING_DIM)
        )

        # Calculate cosine distance between stored embeddings
        # and the customer's query embedding.
        # Lower distance means higher semantic similarity.
        distance = half_embedding.cosine_distance(query_vector)

        # Construct the database query.
        stmt = (
            # Retrieve menu item details and calculated distance.
            select(
                MenuItem,
                distance.label("distance")
            )

            # Join menu items with their stored embeddings.
            .join(
                MenuEmbedding,
                MenuEmbedding.item_id == MenuItem.id
            )

            # Apply all hard filters and restrict the embedding model.
            .where(
                *filters,
                MenuEmbedding.model == settings.EMBEDDING_MODEL
            )

            # Retrieve the most semantically similar items first.
            .order_by(distance)

            # Over-fetch candidates because additional filtering
            # will happen after vector retrieval.
            .limit(self.top_k * 3)
        )

        # Execute the SQL query inside a database session.
        with SessionLocal() as db:
            # The HNSW index applies WHERE filters after picking its nearest rows. Iterative
            # scan (pgvector 0.8+) keeps searching until enough rows pass the filters.
            db.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))
            results = db.execute(stmt).all()

        # Normalize customer allergens for the Python-level
        # allergen verification step.
        user_tokens = (
            normalize_allergens(allergens)
            if allergy_status == "has_allergies"
            else []
        )

        # Store menu items that pass allergen verification.
        candidates = []

        # Process retrieved menu items.
        for item, dist_val in results:

            # Skip an item if a potential allergen conflict exists.
            if user_tokens and has_allergen_conflict(
                item.allergens,
                item.description,
                user_tokens
            ):
                continue

            # Convert the SQLAlchemy object into a dictionary.
            # This makes the result easier to use in other
            # application layers and LangGraph nodes.
            candidates.append({
                "id": item.id,
                "cafe_id": item.cafe_id,
                "name": item.name,
                "description": item.description,
                "price": float(item.price),
                "category": item.category,
                "image_url": item.image_url,
                "diet_label": item.diet_label,
                "diet_reason": item.diet_reason,
                "allergens": item.allergens,

                # Convert cosine distance into a similarity score.
                # This is a ranking score, not a probability.
                "similarity_score": round(
                    1 - float(dist_val), 4
                ),
            })

        # Apply dietary filtering and return only the top K items.
        return filter_by_diet_label(
            candidates,
            dietary_preference
        )[:self.top_k]

    def close(self) -> None:
        """
        Release resources used by the embedding service.
        """
        self.embedding_service.close()
