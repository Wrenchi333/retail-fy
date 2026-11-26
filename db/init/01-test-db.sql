-- Runs once, on the first start of an empty Postgres volume.
-- Separate database for pytest so tests never touch dev data.
CREATE DATABASE retailfy_test OWNER retailfy;
CREATE DATABASE retailfy_e2e OWNER retailfy;
