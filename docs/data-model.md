# Data Model

## 1. Excel menu specification

Each `.xlsx` in `data/` contains `Cafe`, `Menu`, and `Column Guide` (ignored):

**`Cafe` sheet:** `cafe_id`, `cafe_name`, `tagline`, `cuisine`, `location` (1 row per file).

Optional `Cafe` columns, stored together in `cafes.info`: `opening_hours`, `wifi` (`yes` / `no`), `parking`, `restroom`, `charging_points`, `seating`, `payment_methods`. A blank or absent column means "not listed". The Wi-Fi password is never stored. Re-ingesting replaces `cafes.info` with what the sheet says. `location` is stored but the bot does not state it.

**`Menu` sheet:**

| Column | Required | Notes |
|---|---|---|
| `cafe_id` | **Yes** | Must match `Cafe` sheet |
| `cafe_name` | **Yes** | Display name |
| `name` | **Yes** | Unique per `(cafe_id, name)` |
| `description` | **Yes** | Free text; carries diet, spice, and ingredient details |
| `price` | **Yes** | Number > 0 |
| `category` | No | e.g., Beverages, Tiffin & Breakfast |
| `allergens` | No | Comma-separated; blank stored as `NULL` (not specified) |
| `is_available` | **Yes** | Boolean (`TRUE` / `FALSE`) |
| `url` | No | Illustrative dish image URL |

Validation: reject a bad file as a whole with file and row errors; other valid files still load.

## 2. Provided versus inferred data

Diet classification (`diet_label`: `veg` / `non_veg` / `egg` / `unclear`, plus `diet_reason`) is inferred from the description by the LLM during ingestion, recorded in `inferred_fields`, and flagged with `needs_review = true`. Items whose description mentions a known allergen missing from `allergens` are also flagged for review.

## 3. Postgres schema

```sql
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE cafes (
  cafe_id     TEXT PRIMARY KEY,
  name        TEXT NOT NULL,
  tagline     TEXT,
  cuisine     TEXT,
  location    TEXT,
  info        JSONB,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE staff_users (
  id             SERIAL PRIMARY KEY,
  cafe_id        TEXT NOT NULL REFERENCES cafes(cafe_id) ON DELETE CASCADE,
  username       TEXT NOT NULL UNIQUE,
  password_hash  TEXT NOT NULL,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE menu_items (
  id               SERIAL PRIMARY KEY,
  cafe_id          TEXT NOT NULL REFERENCES cafes(cafe_id) ON DELETE CASCADE,
  name             TEXT NOT NULL,
  description      TEXT NOT NULL,
  price            NUMERIC(10,2) NOT NULL CHECK (price >= 0),
  category         TEXT,
  image_url        TEXT,
  diet_label       TEXT NOT NULL DEFAULT 'unclear' CHECK (diet_label IN ('veg','non_veg','egg','unclear')),
  diet_reason      TEXT,
  allergens        TEXT[],
  is_available     BOOLEAN NOT NULL DEFAULT TRUE,
  inferred_fields  TEXT[] NOT NULL DEFAULT '{}',   -- e.g. {'diet_label'}
  needs_review     BOOLEAN NOT NULL DEFAULT FALSE,
  content_hash     TEXT NOT NULL,                  -- detects text changes for re-embedding
  deleted_at       TIMESTAMPTZ,
  created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_menu_items_cafe_active_name ON menu_items (cafe_id, name) WHERE deleted_at IS NULL;

CREATE TABLE menu_embeddings (
  item_id        INT PRIMARY KEY REFERENCES menu_items(id) ON DELETE CASCADE,
  embedded_text  TEXT NOT NULL,
  model          TEXT NOT NULL,
  embedding      vector(384) NOT NULL          -- dimension must match EMBEDDING_DIM
);
CREATE INDEX ON menu_embeddings USING hnsw (embedding vector_cosine_ops);

CREATE TABLE sessions (
  id           UUID PRIMARY KEY,
  preferences  JSONB,                          -- saved diet and allergy answers
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  last_active  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE chat_messages (
  id          BIGSERIAL PRIMARY KEY,
  session_id  UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  role        TEXT NOT NULL CHECK (role IN ('user','assistant')),
  content     TEXT NOT NULL,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE carts (
  session_id  UUID PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
  state       JSONB NOT NULL,      -- LangGraph state incl. cart lines
  version     BIGINT NOT NULL DEFAULT 1, -- incremented on every successful cart mutation
  updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE orders (
  id            SERIAL PRIMARY KEY,
  session_id    UUID NOT NULL REFERENCES sessions(id),
  order_type    TEXT NOT NULL CHECK (order_type IN ('dine_in','takeaway')),
  table_number  TEXT,              -- required for dine_in
  contact       TEXT,              -- name or phone, required for takeaway
  status        TEXT NOT NULL DEFAULT 'placed'
                CHECK (status IN ('placed','preparing','ready','completed')),
  total_amount  NUMERIC(10,2) NOT NULL,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK ((order_type = 'dine_in' AND table_number IS NOT NULL)
      OR (order_type = 'takeaway' AND contact IS NOT NULL))
);

-- One successful order per idempotency key within a customer session.
CREATE TABLE order_idempotency (
  session_id       UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  idempotency_key  TEXT NOT NULL,
  request_hash     TEXT NOT NULL, -- detects key reuse with a different request
  order_id         INT NOT NULL UNIQUE REFERENCES orders(id) ON DELETE CASCADE,
  response         JSONB NOT NULL, -- response returned for safe retries
  created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (session_id, idempotency_key)
);

CREATE TABLE order_items (
  id               SERIAL PRIMARY KEY,
  order_id         INT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
  menu_item_id     INT REFERENCES menu_items(id) ON DELETE SET NULL,
  item_name        TEXT NOT NULL,          -- snapshot
  unit_price       NUMERIC(10,2) NOT NULL, -- snapshot
  quantity         INT NOT NULL CHECK (quantity > 0),
  special_request  TEXT,                   -- flagged for staff, not guaranteed
  line_total       NUMERIC(10,2) NOT NULL
);

CREATE TABLE llm_fallback_log (
  id          BIGSERIAL PRIMARY KEY,
  from_model  TEXT NOT NULL,
  to_model    TEXT,
  reason      TEXT NOT NULL,     -- 429 | timeout | 5xx
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

## 4. Notes

- **Re-embedding:** compare `content_hash` of (name, category, description, allergens). Changing `is_available`, `price`, `image_url`, or `diet_label` never triggers re-embedding. After a staff update (`updated_at` differs from `created_at`) a background task re-embeds the item if its embedding is missing or out of date; the old embedding stays until the new one is saved. Once the check succeeds, `created_at` is set equal to `updated_at`, so on `menu_items` it marks the last checked update rather than when the item was first added; a failed check leaves them different. Ingestion keeps old embeddings and reports how many items need `generate_embeddings`.
- **Snapshots:** `order_items` stores name and price at order time, so later menu edits don't alter past orders.
- **Totals:** `line_total = unit_price * quantity` and `total_amount = sum(line_total)`, computed in Python from DB prices.
- **Cart concurrency:** every successful cart mutation increments `carts.version`. The API requires `expected_version` and performs a conditional update (`WHERE session_id = ... AND version = expected_version`) in a transaction. A zero-row update means the client is stale and receives `409` with the latest cart. This is optimistic concurrency control; no distributed lock is required for v1.
- **Order idempotency:** the unique `(session_id, idempotency_key)` constraint prevents duplicate successful orders. Store a hash of the normalized request and the original response; same key + same request returns the original result, while same key + different request returns `409`. Insert the order, order items, and idempotency record in one transaction.
- **Retention:** default to 30 days for chat messages and customer contact details. A scheduled cleanup job deletes expired `chat_messages` and clears/anonymizes `orders.contact` after 30 days; retain non-identifying order/item records for cafe operations. `sessions.preferences` (allergy and diet answers) is cleared once a session has been idle for the same period. Make the duration configurable and document any exception before launch.
- **Embedding dimension:** changing embedding models requires altering the vector column and re-embedding everything.
- **HNSW:** the index is an implementation choice, not a requirement. Benchmark query latency and result quality against exact vector search using a representative menu before launch; for a few hundred items, exact search may be adequate.
