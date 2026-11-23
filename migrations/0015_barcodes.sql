-- A barcode on the package, so a phone camera scan finds the ingredient.
alter table ingredients add column if not exists barcode text;
create unique index if not exists ingredients_barcode_unique
    on ingredients(location_id, barcode) where barcode is not null;
