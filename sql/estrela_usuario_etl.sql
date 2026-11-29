-- Rodar como admin, conectado no database "dw", DEPOIS de estrela.sql.
-- Troque a senha antes de usar no RDS.
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'etl_user') THEN
    CREATE ROLE etl_user LOGIN PASSWORD 'troque_esta_senha';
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
