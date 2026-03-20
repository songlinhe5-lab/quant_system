#!/bin/bash
# ==========================================
# 🚀 Quant System v0.1 一键闪电发布脚本
# 运行环境：本地开发机 (Mac/Linux)
# ==========================================

# ⚠️ 请将这里的 IP 替换为你真实的 VPS 公网 IP
VPS_IP="154.23.243.83"
VPS_USER="root"
REMOTE_DIR="/root/quant_empire/quant_system_full"

echo "=========================================="
echo "🛸 正在启动跨星际代码传送序列 (v0.7.1) ..."
echo "=========================================="

# 1. 增量热更新代码 (极度安全：排除本地的 .venv, db 数据库和日志)
# rsync 只会传输你修改过的文件，极速且省流
rsync -avz \
    --exclude='.git' \
    --exclude='.venv' \
    --exclude='data/' \
    --exclude='logs/' \
    --exclude='__pycache__' \
    --exclude='.DS_Store' \
    ./ $VPS_USER@$VPS_IP:$REMOTE_DIR/

echo "=========================================="
echo "⚙️  正在触发云端引擎自动重启与重装载 ..."
echo "=========================================="

# 2. 通过 SSH 在云端执行重启指令
ssh $VPS_USER@$VPS_IP << EOF
    cd $REMOTE_DIR
    
    # 激活云端虚拟环境并静默安装可能新增的依赖
    source .venv/bin/activate
    pip install -r requirements.txt -q
    
    # 重启我们写好的守护进程
    sudo systemctl restart quant.service
    
    echo "✅ 云端主脑重启成功！当前生命体征："
    sudo systemctl status quant.service --no-pager | head -n 8

    # 🌟 重启大屏渲染引擎
    sudo systemctl restart quant_dashboard.service
EOF

echo "=========================================="
echo "🎉 部署彻底完成！Quant System v0.7.1 在线运行中！"
echo "=========================================="
