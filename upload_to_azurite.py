from azure.storage.blob import BlobServiceClient

conn = "UseDevelopmentStorage=true"   # means "local Azurite"
service = BlobServiceClient.from_connection_string(conn)

container = service.get_container_client("fake-data")
if not container.exists():
    container.create_container()

for name in ["fake_patients.csv", "fake_consents.csv"]:
    with open(name, "rb") as f:
        container.upload_blob(name, f, overwrite=True)
    print(f"Uploaded {name}")