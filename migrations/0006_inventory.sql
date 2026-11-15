-- 0006_inventory.sql
-- Phase 5: inventory (ingredients, menu items, recipes, counts, deliveries) plus
-- the sales tables inventory reads from (the Clover importer + dashboard come in
-- Phase 6; here they are just seeded so usage/variance compute).

-- ---------------------------------------------------------------------------
-- ingredients
-- ---------------------------------------------------------------------------
create table if not exists ingredients (
    id            uuid primary key default gen_random_uuid(),
    location_id   uuid references locations(id) on delete cascade,
    name          text not null,
    unit          text not null default 'each',      -- oz | g | each
    unit_cost     numeric(10,4) not null default 0,   -- $ per unit
    par_level     numeric(12,2) not null default 0,
    reorder_point numeric(12,2) not null default 0,
    supplier      text,
    storage_area  text,                               -- e.g. Walk-in, Dry Storage
    created_at    timestamptz not null default now(),
    updated_at    timestamptz not null default now(),
    unique (location_id, name)
);
drop trigger if exists ingredients_set_updated_at on ingredients;
create trigger ingredients_set_updated_at before update on ingredients
    for each row execute function set_updated_at();

-- ---------------------------------------------------------------------------
-- menu_items
-- ---------------------------------------------------------------------------
create table if not exists menu_items (
    id             uuid primary key default gen_random_uuid(),
    location_id    uuid references locations(id) on delete cascade,
    name           text not null,
    clover_item_id text unique,
    price_cents    int not null default 0,
    active         boolean not null default true,
    created_at     timestamptz not null default now(),
    updated_at     timestamptz not null default now()
);
drop trigger if exists menu_items_set_updated_at on menu_items;
create trigger menu_items_set_updated_at before update on menu_items
    for each row execute function set_updated_at();

-- ---------------------------------------------------------------------------
-- recipes: menu item -> ingredient quantity per unit sold
-- ---------------------------------------------------------------------------
create table if not exists recipes (
    id           uuid primary key default gen_random_uuid(),
    menu_item_id uuid not null references menu_items(id) on delete cascade,
    ingredient_id uuid not null references ingredients(id) on delete cascade,
    quantity     numeric(12,4) not null default 0,
    created_at   timestamptz not null default now(),
    updated_at   timestamptz not null default now(),
    unique (menu_item_id, ingredient_id)
);
drop trigger if exists recipes_set_updated_at on recipes;
create trigger recipes_set_updated_at before update on recipes
    for each row execute function set_updated_at();
create index if not exists idx_recipes_ingredient on recipes(ingredient_id);

-- ---------------------------------------------------------------------------
-- stock_counts
-- ---------------------------------------------------------------------------
create table if not exists stock_counts (
    id           uuid primary key default gen_random_uuid(),
    ingredient_id uuid not null references ingredients(id) on delete cascade,
    counted_qty  numeric(12,2) not null,
    counted_at   timestamptz not null default now(),
    counted_by   uuid references employees(id) on delete set null,
    created_at   timestamptz not null default now()
);
create index if not exists idx_stock_counts_ingredient on stock_counts(ingredient_id, counted_at);

-- ---------------------------------------------------------------------------
-- deliveries
-- ---------------------------------------------------------------------------
create table if not exists deliveries (
    id           uuid primary key default gen_random_uuid(),
    ingredient_id uuid not null references ingredients(id) on delete cascade,
    qty          numeric(12,2) not null,
    unit_cost    numeric(10,4) not null default 0,
    received_at  timestamptz not null default now(),
    received_by  uuid references employees(id) on delete set null,
    created_at   timestamptz not null default now()
);
create index if not exists idx_deliveries_ingredient on deliveries(ingredient_id, received_at);

-- ---------------------------------------------------------------------------
-- sales (Clover-shaped; importer + dashboard in Phase 6)
-- ---------------------------------------------------------------------------
create table if not exists sales_orders (
    id                uuid primary key default gen_random_uuid(),
    location_id       uuid references locations(id) on delete cascade,
    clover_order_id   text unique,
    ordered_at        timestamptz not null,     -- Clover createdTime
    total_cents       int not null default 0,
    employee_clover_id text,
    created_at        timestamptz not null default now()
);
create index if not exists idx_sales_orders_time on sales_orders(location_id, ordered_at);

create table if not exists sales_line_items (
    id             uuid primary key default gen_random_uuid(),
    order_id       uuid not null references sales_orders(id) on delete cascade,
    clover_item_id text,
    name           text,
    price_cents    int not null default 0,
    quantity       numeric(10,2) not null default 1,
    created_at     timestamptz not null default now()
);
create index if not exists idx_sales_line_order on sales_line_items(order_id);
create index if not exists idx_sales_line_item on sales_line_items(clover_item_id);
