-- Creates the PostgreSQL role and the database for the project.
-- Run it ONCE as the "postgres" superuser.
--
-- 1. Replace REPLACE_WITH_A_STRONG_PASSWORD with your own password
--    (the same password goes into DB_PASSWORD in the ".env" file).
-- 2. Run the two statements, for example:
--      psql -U postgres -f scripts/create_database.sql
--    In pgAdmin (Query Tool) run them ONE AT A TIME: select a statement and press F5.

CREATE ROLE selfemployed LOGIN PASSWORD 'REPLACE_WITH_A_STRONG_PASSWORD' CREATEDB;

CREATE DATABASE selfemployed OWNER selfemployed ENCODING 'UTF8';
