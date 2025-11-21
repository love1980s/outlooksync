#!/bin/bash

# ============================================================================
# 群晖NAS WebDAV中转服务部署脚本
# ============================================================================

set -e  # 遇到错误立即退出

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# 配置参数
DEPLOY_ENV=${1:-production}
CONFIG_FILE="config/webdav_proxy.yaml"
SERVICE_NAME="webdav-proxy"
DEPLOY_USER=${DEPLOY_USER:-webdav}

# 日志函数
log_info() { echo -e "${BLUE}[INFO]${NC} $1"; }
log_success() { echo -e "${GREEN}[SUCCESS]${NC} $1"; }
log_warning() { echo -e "${YELLOW}[WARNING]${NC} $1"; }
log_error() { echo -e "${RED}[ERROR]${NC} $1"; }

# 验证配置
validate_config() {
    log_info "验证配置文件..."
    
    if [ ! -f "$CONFIG_FILE" ]; then
        log_error "配置文件不存在: $CONFIG_FILE"
        exit 1
    fi
    
    # 检查必需字段
    if ! grep -q "host:" "$CONFIG_FILE"; then
        log_error "配置文件中缺少host字段"
        exit 1
    fi
    
    if ! grep -q "port:" "$CONFIG_FILE"; then
        log_error "配置文件中缺少port字段"
        exit 1
    fi
    
    # 验证JWT密钥
    if grep -q "your-super-secret-jwt-key" "$CONFIG_FILE"; then
        log_warning "检测到默认JWT密钥，请生成生产环境密钥"
        JWT_KEY=$(openssl rand -base64 32)
        sed -i "s/your-super-secret-jwt-key-change-in-production/$JWT_KEY/g" "$CONFIG_FILE"
        log_success "已生成新的JWT密钥"
    fi
    
    log_success "配置验证完成"
}

# 停止服务
stop_service() {
    log_info "停止现有服务..."
    
    if systemctl is-active --quiet "$SERVICE_NAME"; then
        sudo systemctl stop "$SERVICE_NAME"
        log_success "服务已停止"
    else
        log_warning "服务未运行"
    fi
}

# 备份数据
backup_data() {
    log_info "备份数据和配置..."
    
    BACKUP_DIR="backups/deploy_$(date +%Y%m%d_%H%M%S)"
    mkdir -p "$BACKUP_DIR"
    
    # 备份配置文件
    if [ -f "$CONFIG_FILE" ]; then
        cp "$CONFIG_FILE" "$BACKUP_DIR/"
        log_success "配置文件已备份"
    fi
    
    # 备份数据库
    if [ -f "data/webdav.db" ]; then
        cp "data/webdav.db" "$BACKUP_DIR/"
        log_success "数据库已备份"
    fi
    
    # 清理旧备份（保留最近5个）
    ls -1t backups/deploy_* | tail -n +6 | xargs -r rm -rf
    log_success "备份完成: $BACKUP_DIR"
}

# 部署应用
deploy_app() {
    log_info "部署应用到 $DEPLOY_ENV 环境..."
    
    # 设置环境变量
    export WEBDAV_ENV=$DEPLOY_ENV
    export WEBDAV_CONFIG_PATH="$CONFIG_FILE"
    export PYTHONPATH="$(pwd)"
    
    # 重新加载systemd
    sudo systemctl daemon-reload
    
    # 启动服务
    sudo systemctl enable "$SERVICE_NAME"
    sudo systemctl start "$SERVICE_NAME"
    
    # 等待服务启动
    sleep 5
    
    # 验证服务状态
    if systemctl is-active --quiet "$SERVICE_NAME"; then
        log_success "服务启动成功"
    else
        log_error "服务启动失败"
        sudo journalctl -u "$SERVICE_NAME" --no-pager -n 20
        exit 1
    fi
}

# 健康检查
health_check() {
    log_info "执行健康检查..."
    
    local max_attempts=30
    local attempt=1
    
    while [ $attempt -le $max_attempts ]; do
        if curl -sf http://localhost:8000/health > /dev/null 2>&1; then
            log_success "健康检查通过"
            return 0
        fi
        
        log_info "健康检查失败，重试中... ($attempt/$max_attempts)"
        sleep 2
        attempt=$((attempt + 1))
    done
    
    log_error "健康检查失败"
    return 1
}

# 性能检查
performance_check() {
    log_info "执行性能检查..."
    
    # 检查内存使用
    local memory_usage=$(ps -o %mem= -p $(pgrep -f "webdav_proxy.py") | head -1)
    if (( $(echo "$memory_usage > 80" | bc -l) )); then
        log_warning "内存使用率较高: $memory_usage%"
    fi
    
    # 检查响应时间
    local response_time=$(curl -o /dev/null -s -w "%{time_total}" http://localhost:8000/health)
    log_info "响应时间: ${response_time}s"
    
    if (( $(echo "$response_time > 5" | bc -l) )); then
        log_warning "响应时间较长"
    fi
    
    log_success "性能检查完成"
}

# 主函数
main() {
    echo -e "${BLUE}========================================${NC}"
    echo -e "${BLUE}  WebDAV代理服务部署脚本${NC}"
    echo -e "${BLUE}  环境: $DEPLOY_ENV${NC}"
    echo -e "${BLUE}========================================${NC}"
    
    # 检查部署用户
    if [ "$USER" != "$DEPLOY_USER" ] && [ "$EUID" -ne 0 ]; then
        log_warning "建议以 $DEPLOY_USER 用户或root身份运行"
    fi
    
    validate_config
    stop_service
    backup_data
    deploy_app
    
    if health_check; then
        performance_check
        log_success "部署完成！"
        echo ""
        echo -e "${YELLOW}服务信息：${NC}"
        echo -e "状态: ${GREEN}运行中${NC}"
        echo -e "WebDAV: ${BLUE}http://localhost:8000${NC}"
        echo -e "监控: ${BLUE}http://localhost:8001/metrics${NC}"
        echo -e "日志: ${BLUE}sudo journalctl -u $SERVICE_NAME -f${NC}"
    else
        log_error "部署失败，服务未通过健康检查"
        exit 1
    fi
}

# 脚本入口
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    main "$@"
fi