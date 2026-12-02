-- PLACEHOLDER seed data: fictional cafes clustered around a sample point
-- (40.7128, -74.0060). Replace with 20-30 real cafes in your city before
-- collecting real check-ins.
INSERT INTO cafes (name, address, location) VALUES
  ('Petal & Pour',       'Sample St 1',  ST_MakePoint(-74.0060, 40.7128)::geography),
  ('Steam Garden',       'Sample St 2',  ST_MakePoint(-74.0042, 40.7139)::geography),
  ('The Quiet Grind',    'Sample St 3',  ST_MakePoint(-74.0081, 40.7115)::geography),
  ('Golden Hour Coffee', 'Sample St 4',  ST_MakePoint(-74.0025, 40.7150)::geography),
  ('Brick & Bean',       'Sample St 5',  ST_MakePoint(-74.0098, 40.7102)::geography),
  ('Low Light Roasters', 'Sample St 6',  ST_MakePoint(-74.0070, 40.7161)::geography),
  ('Common Table',       'Sample St 7',  ST_MakePoint(-74.0011, 40.7121)::geography),
  ('Fern Cafe',          'Sample St 8',  ST_MakePoint(-74.0110, 40.7140)::geography);
