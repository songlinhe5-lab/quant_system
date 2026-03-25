from functools import wraps
import time

def async_ttl_cache(ttl_seconds=60):
    cache = {}
    def decorator(func):
        @wraps(func)
        async def wrapper(self, *args, **kwargs):
            key = str(args) + str(kwargs)
            now = time.time()
            if key in cache and now - cache[key][1] < ttl_seconds:
                return cache[key][0] # 命中缓存，极速返回
            result = await func(self, *args, **kwargs)
            cache[key] = (result, now)
            return result
        return wrapper
    return decorator