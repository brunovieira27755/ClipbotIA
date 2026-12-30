"""Private storage layout shared by the web API and rendering worker."""
MAX_FILE_BYTES = 200_000_000
DIRECT_MAX_BYTES = 2_000_000_000
DIRECT_SOURCE = "source-railway-multipart-v3.mp4"
SINGLE_OBJECT_BYTES = 50_000_000
PART_BYTES = 32_000_000
PART_BUCKET = "project-upload-parts"


def storage_objects(bucket, path, declared_size):
    """Legacy and small uploads keep their original object key."""
    if bucket=="videos-originais" and path.endswith("/"+DIRECT_SOURCE):
        if type(declared_size) is not int or not MAX_FILE_BYTES<declared_size<=DIRECT_MAX_BYTES:
            raise ValueError("Tamanho inválido para envio direto")
        return [(bucket,path,declared_size)]
    if declared_size is None or declared_size <= SINGLE_OBJECT_BYTES:
        return [(bucket, path, declared_size)]
    if declared_size > MAX_FILE_BYTES:
        raise ValueError("Arquivo acima do limite")
    return [(PART_BUCKET, f"{path}/part-{offset // PART_BYTES}",
             min(PART_BYTES, declared_size - offset))
            for offset in range(0, declared_size, PART_BYTES)]
