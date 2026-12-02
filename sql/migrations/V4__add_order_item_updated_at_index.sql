-- Create index for updated_at column to improve query performance
CREATE INDEX order_item_updated_at_id_idx ON order_item (updated_at, id);
