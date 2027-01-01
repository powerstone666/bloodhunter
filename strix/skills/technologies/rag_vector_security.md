---
name: rag_vector_security
description: "RAG pipeline and vector database security testing (Qdrant, Chroma, Weaviate, Milvus, OpenSearch): exposed collections, cross-tenant metadata filter bypass, and document poisoning."
---

# RAG & Vector Database Security Testing

1. **Exposed vector stores:**
   - **Qdrant (`6333`):** `GET /collections`, `POST /collections/<name>/points/scroll`
   - **Chroma (`8000`):** `GET /api/v1/collections`, `POST /api/v1/collections/<id>/get`
   - **Weaviate (`8080`):** `GET /v1/schema`, `POST /v1/graphql`
   - **Milvus / OpenSearch (`9200`):** `GET /_cat/indices`
2. **Cross-tenant isolation & filter bypass:**
   - Test `tenant_id`, `org_id`, or `namespace` tampering (`repeat_request` with `json_patch` or `identity_diff`) in retrieval/search APIs.
   - Verify whether documents indexed by `user_a` can be retrieved by `user_b`.
3. **RAG poisoning & indirect injection:**
   - Test whether uploaded/indexed files can inject hidden instructions into retrieved chunks for other users' queries (pair with `llm_prompt_injection`).
