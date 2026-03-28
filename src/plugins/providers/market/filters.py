import os
import json
import logging
from typing import List

logger = logging.getLogger("IngestionFilters")

class NewsDeduplicationFilter:
    """
    📰 物理级新闻去重滤网 (News Deduplication Filter)
    工作于感知层第一阶管线，负责物理防重与持久化记忆管理。
    """
    def __init__(self, cache_file_path: str, max_capacity: int = 10000):
        self.cache_file = cache_file_path
        self.max_capacity = max_capacity
        self.seen_hashes: List[str] = []
        self._load_state()

    def _load_state(self):
        """加载历史记忆"""
        if os.path.exists(self.cache_file):
            try:
                with open(self.cache_file, 'r', encoding='utf-8') as f:
                    self.seen_hashes = json.load(f).get("seen_hashes", [])
                logger.info(f"💾 [感知层滤网] 成功挂载记忆文件，已加载 {len(self.seen_hashes)} 条历史印记。")
            except Exception as e:
                logger.error(f"❌ [感知层滤网] 加载历史印记失败: {e}")

    def save_state(self):
        """持久化当前记忆并进行物理瘦身"""
        try:
            os.makedirs(os.path.dirname(self.cache_file), exist_ok=True)
            # 物理截断：防止内存黑洞
            if len(self.seen_hashes) > self.max_capacity:
                self.seen_hashes = self.seen_hashes[-self.max_capacity:]
            with open(self.cache_file, 'w', encoding='utf-8') as f:
                json.dump({"seen_hashes": self.seen_hashes}, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"❌ [感知层滤网] 保存历史印记失败: {e}")

    def is_duplicate(self, unique_id: str) -> bool:
        """
        核心拦截逻辑：检查并放行
        如果已存在，返回 True (拦截)
        如果是新数据，记录并返回 False (放行)
        """
        if not unique_id: 
            return True # 没有 ID 的脏数据直接拦截
            
        if unique_id in self.seen_hashes:
            return True
            
        self.seen_hashes.append(unique_id)
        return False