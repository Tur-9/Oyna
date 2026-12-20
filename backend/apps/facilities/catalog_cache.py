import logging
from hashlib import sha256
from urllib.parse import urlencode
from uuid import uuid4

from django.core.cache import caches
from django.db import transaction
from redis.exceptions import RedisError
from rest_framework.response import Response

logger = logging.getLogger(__name__)
GENERATION_KEY = "catalog-generation-online-booking"
CATALOG_TTL = 30
LOOKUP_TTL = 300


def rotate_generation():
    try:
        caches["catalog"].set(GENERATION_KEY, uuid4().hex, timeout=None)
    except RedisError:
        logger.warning("Could not invalidate the public catalog cache.")


def invalidate_catalog(using=None):
    transaction.on_commit(rotate_generation, using=using)


def cached_list(request, ttl, load):
    cache = caches["catalog"]
    try:
        generation = cache.get_or_set(GENERATION_KEY, lambda: uuid4().hex, timeout=None)
        # The paginated payload includes links derived from the original URL and origin.
        query = urlencode(sorted(request.query_params.items()))
        url = request.build_absolute_uri(request.path + (f"?{query}" if query else ""))
        key = f"catalog:{generation}:{sha256(url.encode()).hexdigest()}"
        found = cache.get(key)
    except RedisError:
        return load()
    if found is not None:
        return Response(found)
    result = load()
    if result.status_code == 200:
        try:
            cache.set(key, result.data, timeout=ttl)
        except RedisError:
            pass
    return result
