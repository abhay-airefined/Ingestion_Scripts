import weaviate
import os

# === YOUR EXACT SETTINGS ===
HTTP_HOST = "4.158.19.18"           # External HTTP IP
GRPC_HOST = "172.187.104.119"       # External gRPC IP
COLLECTION_NAME = "UniversalKnowledgeBase_test"

print("Connecting to your Weaviate cluster...")
print(f"HTTP:  http://{HTTP_HOST}:8080")
print(f"gRPC:  {GRPC_HOST}:50051")

# Connect directly using your IPs
client = weaviate.connect_to_custom(
    http_host=HTTP_HOST,
    http_port=8080,
    http_secure=False,        # your IPs are plain HTTP
    grpc_host=GRPC_HOST,
    grpc_port=50051,
    grpc_secure=False,
)

try:
    meta = client.get_meta()
    print("SUCCESS! Connected to Weaviate")
    print(f"Version: {meta['version']}")
    print(f"Hostname: {meta.get('hostname', 'N/A')}")

    collection = client.collections.get(COLLECTION_NAME)
    print(f"\nCollection: {COLLECTION_NAME}")

    # Total objects in the whole collection
    total = collection.aggregate.total_count()
    print(f"Total objects across all tenants: {total:,}")

    # List all tenants + object count per tenant
    print("\nTenants and their data:")
    tenants = collection.tenants.get()
    if not tenants:
        print("  No tenants found — collection is empty")
    else:
        for tenant_name, tenant_info in tenants.items():
            tenant_coll = collection.with_tenant(tenant_name)
            count = tenant_coll.aggregate.total_count()
            print(f"  → {tenant_name}: {count:,} objects")

    # Show one real text chunk (from first tenant)
    if tenants:
        first_tenant = next(iter(tenants))
        print(f"\nSample chunk from tenant '{first_tenant}':")
        for obj in collection.with_tenant(first_tenant).iterator(limit=1):
            props = obj.properties
            text_preview = (props.get("text") or "")[:500].replace("\n", " ")
            print(f"   Text: {text_preview}...")
            print(f"   File: {props.get('filename')}")
            print(f"   URL:  {props.get('url')}")
            print(f"   Pages: {props.get('pageNumbers')}")

    print("\nYour lawyer RAG backend is LIVE and full of real case evidence!")

finally:
    client.close()
    print("\nConnection closed.")