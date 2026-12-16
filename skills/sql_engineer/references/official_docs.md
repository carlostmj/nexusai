# Official docs - sql_engineer

Checked 2026-12-15. Confirm project-version compatibility before applying examples.

- [SQLite EXPLAIN QUERY PLAN](https://www.sqlite.org/eqp.html)
- [SQLAlchemy 2.0 tutorial](https://docs.sqlalchemy.org/en/20/tutorial/)
- [PostgreSQL EXPLAIN](https://www.postgresql.org/docs/current/sql-explain.html)

## Practical use

Confirm dialect/version. Placeholders accept values, not column names or sort order; use an allowlist for identifiers. Test migrations/rollback against a disposable database and validate counts/invariants.
