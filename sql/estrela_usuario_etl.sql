-- Rodar como admin, conectado no database "dw", DEPOIS de estrela.sql.
-- A senha não fica neste arquivo: depois de rodar, defina pelo pgAdmin (Login/Group Roles > etl_user >
-- Properties > Definition) ou com ALTER ROLE etl_user PASSWORD '...'; rodado à parte, sem salvar.
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'etl_user') THEN
    CREATE ROLE etl_user LOGIN;
  END IF;
END $$;

GRANT CONNECT ON DATABASE dw TO etl_user;
GRANT USAGE ON SCHEMA estrela TO etl_user;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA estrela TO etl_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA estrela TO etl_user;
-- Para tabelas criadas no futuro por este mesmo admin:
ALTER DEFAULT PRIVILEGES IN SCHEMA estrela
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO etl_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA estrela
  GRANT USAGE, SELECT ON SEQUENCES TO etl_user;
