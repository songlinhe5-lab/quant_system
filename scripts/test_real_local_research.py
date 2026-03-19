import os
import sys
import asyncio
import logging
from pathlib import Path

# 强制将项目根目录加入环境变量，确保能找到 src
sys.path.append(os.getcwd())

from src.plugins.tools.research_tools import LocalResearchTool

# 配置独立的日志输出
logging.basicConfig(level=logging.INFO, format='%(asctime)s | %(levelname)-4.4s | %(name)-14.14s | %(message)s')
logger = logging.getLogger("RealFileTest")

async def test_real_file_read():
    logger.info("🧪 正在启动 [真实物理文件读取] 深度追踪沙盒测试...")
    
    tool = LocalResearchTool()
    symbol = "US.AAPL"
    
    # 1. 自动寻址真实的物理数据目录
    project_root = Path(os.getcwd())
    report_dir = project_root / "data" / "research_reports"
    os.makedirs(report_dir, exist_ok=True)
    
    # 2. 构造一份真实的 Markdown 测试研报
    test_md_path = report_dir / f"{symbol}_2026_Q1_real_test.md"
    test_content = (
        "# AAPL 2026 Q1 真实物理研报压测\n\n"
        "## 核心摘要\n"
        "这是我们在物理硬盘上创建的一份真实的 Markdown 研报。\n"
        "苹果公司在 2026 年 Q1 的 Vision Pro 3 销量远超华尔街预期，带动可穿戴设备营收大幅增长 45%。\n"
        "同时，Apple Intelligence 的企业级订阅数突破了 5000 万。\n\n"
        "## 结论\n"
        "基于基本面强劲反转，强烈建议 BUY，目标价上调至 300 美元。"
    )
    
    try:
        # 3. 将测试数据真正写入物理硬盘
        logger.info(f"✍️ 正在将真实的测试研报写入物理硬盘: {test_md_path}")
        with open(test_md_path, "w", encoding="utf-8") as f:
            f.write(test_content)
            
        # 💡 如果您想测试 PDF，请在此刻暂停，手动将真实的 PDF 文件放入 data/research_reports/ 目录！
        # 比如命名为 US.AAPL_Annual_Report.pdf
        
        # 4. 触发工具执行 (完全不使用任何 Mock，真枪实弹跑逻辑)
        logger.info(f"🔍 触发 LocalResearchTool，开始全盘扫描与提取...")
        result = await tool.execute(symbol=symbol)
        
        # 5. 打印并验证结果
        print("\n" + "✨" * 25)
        print("📑 工具返回的真实物理读取结果 (Raw Output):")
        print("-" * 50)
        print(result)
        print("-" * 50 + "\n")
        
        # 验证提取的内容是否完整
        if "error" in str(result).lower():
            logger.error(f"❌ 工具执行异常: {result}")
        elif "Vision Pro 3" in str(result) and "5000 万" in str(result):
            logger.info("✅ 真实物理读取测试大获全胜！工具成功突破沙盒，完美提取了硬盘文件内容。")
        else:
            logger.warning("⚠️ 读取成功，但未能完全匹配预设内容。如果你放入了真实的 PDF，请检查上面打印的解析文本是否有乱码。")
            
    except Exception as e:
        logger.error(f"💥 测试过程发生未捕获异常: {e}", exc_info=True)
    finally:
        # 6. 清理现场，保持环境整洁
        if os.path.exists(test_md_path):
            os.remove(test_md_path)
            logger.info(f"🧹 测试完毕，已自动清理临时 Markdown 文件。")

if __name__ == "__main__":
    asyncio.run(test_real_file_read())