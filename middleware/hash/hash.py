import hashlib


def hash_string(input_string: str) -> str:
    hash_object = hashlib.sha256()
    hash_object.update(input_string.encode("utf-8"))
    return hash_object.hexdigest()
