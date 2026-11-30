-- What app and read roles can do.
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO dataforge_app;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO dataforge_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO dataforge_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO dataforge_reader;
REVOKE ALL ON flyway_schema_history FROM dataforge_app, dataforge_reader;
