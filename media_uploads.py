"""Private storage layout shared by the web API and rendering worker."""
DEFAULT_SOURCE_BYTES = 200_000_000
MAX_SOURCE_BYTES = 2_000_000_000
MAX_LOWER_BYTES = 200_000_000
MAX_MUSIC_BYTES = 32_000_000
SINGLE_OBJECT_BYTES = 50_000_000
PART_BYTES = 32_000_000
PART_BUCKET = "project-upload-parts"


def max_file_bytes(bucket):
    if bucket == "videos-originais":
        return MAX_SOURCE_BYTES
    if bucket == "project-soundtracks":
        return MAX_MUSIC_BYTES
    return MAX_LOWER_BYTES


def storage_objects(bucket, path, declared_size):
    """Legacy and small uploads keep their original object key."""
    if declared_size is not None and not 0 < declared_size <= max_file_bytes(bucket):
        raise ValueError("Arquivo acima do limite ou vazio")
    if declared_size is None or declared_size <= SINGLE_OBJECT_BYTES:
        return [(bucket, path, declared_size)]
    return [(PART_BUCKET, f"{path}/part-{offset // PART_BYTES}",
             min(PART_BYTES, declared_size - offset))
            for offset in range(0, declared_size, PART_BYTES)]
