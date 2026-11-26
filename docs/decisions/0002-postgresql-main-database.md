# 0002. PostgreSQL (with pgvector) as the main database

- **Status:** Accepted
- **Date:** 2026-11-26

## Context

SupplySense stores business transactions for many companies: orders, deliveries, invoices, payments, disputes.
These records involve money, so a save must never be half-done. The same platform also needs:

- strict isolation between companies (tenants),
- flexible fields from document extraction (line items differ per invoice),
- vector search for the assistant (RAG),
- storage for agent state, approvals and the audit log,
- a database for supporting tools (Keycloak, Airflow, MLflow),
- a clear path to a managed cloud database.

## Options considered

1. **PostgreSQL with pgvector.** Relational with ACID transactions, row-level security, JSONB for flexible data,
   vector search through pgvector. Free, open source, widely used, offered as a managed service on AWS (RDS, Aurora).
2. **MongoDB (document database).** Flexible schema, but weaker fit for linked financial records
   (orders to invoices to payments) and for database-enforced tenant isolation.
3. **PostgreSQL plus a dedicated vector database (Qdrant, Pinecone).** Better at very large embedding volumes,
   but one more system to run, secure and keep in sync with tenant permissions.
4. **Amazon DynamoDB.** Scales automatically and needs no server management, but ties the design to AWS
   and makes reporting queries and joins harder.

## Decision

Option 1. PostgreSQL is the system of record for all business data, with:

- **row-level security** so the database itself blocks cross-company reads,
- **JSONB** columns for extracted document fields,
- **pgvector** for assistant embeddings, stored next to the data they describe and filtered by company,
- separate databases on the same server for Keycloak, Airflow and MLflow.

Redis handles caching, sessions, rate-limit counters and the first version of the event stream.
Object storage (MinIO locally, Amazon S3 in the cloud) holds uploaded files.

## Consequences

- One database technology to learn, back up, monitor and secure.
- Tenant isolation is enforced twice: in application code and in the database.
- Moving to the cloud means switching to Amazon RDS or Aurora PostgreSQL, without redesign.
- If embeddings grow to many millions, a dedicated vector database can be added later behind the same retrieval interface.
- If analytics across years of data becomes heavy, a data warehouse can be added later, fed from PostgreSQL.
