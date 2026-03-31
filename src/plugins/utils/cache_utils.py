from functools import wraps
import time

# 模块级缓存,确保所有工具实例共享
_shared_cache = {}

def async_ttl_cache(ttl_seconds=60):
    def decorator(func):
        @wraps(func)
        async def wrapper(self, *args, **kwargs):
            # 🌟 使用函数限定名和参数组合作为唯一键,防止不同工具的缓存冲突
            key = (func.__qualname__, str(args), str(kwargs))
            now = time.time()
            
            if key in _shared_cache and now - _shared_cache[key][1] < ttl_seconds:
                return _shared_cache[key][0] # 命中缓存，极速返回
                
            result = await func(self, *args, **kwargs)
            _shared_cache[key] = (result, now)
            return result
        return wrapper
    return decorator