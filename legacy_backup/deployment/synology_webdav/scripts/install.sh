#!/bin/bash

# WebDAV代理服务安装脚本
set -e

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# 日志函数
log_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

log_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

log_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# 检查系统要求
check_system() {
    log_info "检查系统要求..."
    
    # 检查Python版本
    if ! command -v python3 &> /dev/null; then
        log_error "Python 3 未安装"
        exit 1
    fi
    
    python_version=$(python3 --version | cut -d' ' -f2 | cut -d'.' -f1-2)
    if [[ $(echo "$python_version 3.8" | awk '{print ($1 >= $2)}') -eq 0 ]]; then
        log_error "Python版本需要 >= 3.8，当前版本: $python_version"
        exit 1
    fi
    
    # 检查pip
    if ! command -v pip3 &> /dev/null; then
        log_error "pip3 未安装"
        exit 1
    fi
    
    log_success "系统要求检查通过"
}

# 安装依赖
install_dependencies() {
    log_info "安装Python依赖包..."
    
    # 创建虚拟环境
    if [ ! -d "venv" ]; then
        python3 -m venv venv
        log_success "虚拟环境创建完成"
    fi
    
    # 激活虚拟环境
    source venv/bin/activate
    
    # 升级pip
    pip install --upgrade pip
    
    # 安装依赖
    pip install -r requirements.txt
    log_success "依赖包安装完成"
}

# 创建目录结构
create_directories() {
    log_info "创建目录结构..."
    
    directories=(
        "logs"
        "cache"
        "data"
        "backups"
        "ssl"
        "config/backup"
    )
    
    for dir in "${directories[@]}"; do
        mkdir -p "$dir"
        log_success "创建目录: $dir"
    done
}

# 生成配置文件
generate_config() {
    log_info "生成配置文件..."
    
    # 复制示例配置
    if [ ! -f "config/webdav_proxy.yaml" ]; then
        cp config/webdav_proxy.yaml config/webdav_proxy.yaml.example 2>/dev/null || true
        log_success "配置文件已生成: config/webdav_proxy.yaml"
    fi
    
    # 生成JWT密钥
    if ! grep -q "your-super-secret-jwt-key" config/webdav_proxy.yaml; then
        JWT_KEY=$(openssl rand -base64 32)
        sed -i "s/your-super-secret-jwt-key-change-in-production/$JWT_KEY/g" config/webdav_proxy.yaml
        log_success "JWT密钥已生成"
    fi
    
    # 创建systemd服务文件
    create_systemd_service
}

# 创建systemd服务
create_systemd_service() {
    log_info "创建systemd服务..."
    
    SERVICE_FILE="/etc/systemd/system/webdav-proxy.service"
    
    cat > "$SERVICE_FILE" << EOF
[Unit]
Description=WebDAV Proxy Service
After=network.target redis.service
Requires=network.target

[Service]
Type=simple
User=webdav
Group=webdav
WorkingDirectory=$(pwd)
Environment=PATH=$(pwd)/venv/bin
Environment=PYTHONPATH=$(pwd)
ExecStart=$(pwd)/venv/bin/python src/webdav_proxy.py
ExecReload=/bin/kill -HUP \$MAINPID
Restart=always
RestartSec=10

# 安全设置
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$(pwd)

# 日志
StandardOutput=journal
StandardError=journal
SyslogIdentifier=webdav-proxy

[Install]
WantedBy=multi-user.target
EOF

    log_success "systemd服务文件已创建: $SERVICE_FILE"
}

# 安装Redis
install_redis() {
    log_info "安装Redis缓存服务..."
    
    # 检查Redis是否已安装
    if command -v redis-server &> /dev/null; then
        log_warning "Redis已安装"
        return
    fi
    
    # 安装Redis
    if command -v apt-get &> /dev/null; then
        sudo apt-get update
        sudo apt-get install -y redis-server
    elif command -v yum &> /dev/null; then
        sudo yum install -y redis
    else
        log_error "不支持的包管理器"
        exit 1
    fi
    
    # 启动Redis服务
    sudo systemctl enable redis
    sudo systemctl start redis
    
    log_success "Redis安装完成"
}

# 创建系统用户
create_user() {
    log_info "创建系统用户..."
    
    if ! id "webdav" &>/dev/null; then
        sudo useradd --system --shell /bin/false --home /var/lib/webdav-proxy --create-home webdav
        log_success "用户webdav创建完成"
    else
        log_warning "用户webdav已存在"
    fi
    
    # 设置文件权限
    sudo chown -R webdav:webdav .
    sudo chmod 755 .
    sudo chmod -R 644 config/
    sudo chmod 600 config/webdav_proxy.yaml
}

# 设置防火墙
setup_firewall() {
    log_info "配置防火墙..."
    
    # 检查UFW
    if command -v ufw &> /dev/null; then
        sudo ufw allow 8000/tcp comment "WebDAV Proxy"
        sudo ufw allow 8001/tcp comment "Prometheus Metrics"
        log_success "UFW防火墙规则已添加"
    elif command -v firewall-cmd &> /dev/null; then
        sudo firewall-cmd --permanent --add-port=8000/tcp
        sudo firewall-cmd --permanent --add-port=8001/tcp
        sudo firewall-cmd --reload
        log_success "FirewallD规则已添加"
    else
        log_warning "未检测到防火墙，请手动配置端口8000和8001"
    fi
}

# 主函数
main() {
    echo -e "${BLUE}========================================${NC}"
    echo -e "${BLUE}  WebDAV代理服务安装脚本${NC}"
    echo -e "${BLUE}========================================${NC}"
    
    # 检查是否为root用户
    if [ "$EUID" -eq 0 ]; then
        log_error "请不要使用root用户运行此脚本"
        exit 1
    fi
    
    check_system
    create_directories
    create_user
    install_dependencies
    generate_config
    install_redis
    setup_firewall
    
    echo -e "${GREEN}========================================${NC}"
    echo -e "${GREEN}  安装完成！${NC}"
    echo -e "${GREEN}========================================${NC}"
    echo -e "${YELLOW}下一步操作：${NC}"
    echo -e "1. 编辑配置文件: ${BLUE}vi config/webdav_proxy.yaml${NC}"
    echo -e "2. 启动服务: ${BLUE}sudo systemctl start webdav-proxy${NC}"
    echo -e "3. 检查状态: ${BLUE}sudo systemctl status webdav-proxy${NC}"
    echo -e "4. 查看日志: ${BLUE}sudo journalctl -u webdav-proxy -f${NC}"
    echo ""
    echo -e "访问地址:"
    echo -e "  WebDAV服务: ${BLUE}http://localhost:8000${NC}"
    echo -e "  监控指标: ${BLUE}http://localhost:8001/metrics${NC}"
}

# 脚本入口
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    main "$@"
fi
#!/bin/bash

# WebDAV代理服务安装脚本
set -e

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# 日志函数
log_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

log_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

log_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# 检查系统要求
check_system() {
    log_info "检查系统要求..."
    
    # 检查Python版本
    if ! command -v python3 &> /dev/null; then
        log_error "Python 3 未安装"
        exit 1
    fi
    
    python_version=$(python3 --version | cut -d' ' -f2 | cut -d'.' -f1-2)
    if [[ $(echo "$python_version 3.8" | awk '{print ($1 >= $2)}') -eq 0 ]]; then
        log_error "Python版本需要 >= 3.8，当前版本: $python_version"
        exit 1
    fi
    
    # 检查pip
    if ! command -v pip3 &> /dev/null; then
        log_error "pip3 未安装"
        exit 1
    fi
    
    log_success "系统要求检查通过"
}

# 安装依赖
install_dependencies() {
    log_info "安装Python依赖包..."
    
    # 创建虚拟环境
    if [ ! -d "venv" ]; then
        python3 -m venv venv
        log_success "虚拟环境创建完成"
    fi
    
    # 激活虚拟环境
    source venv/bin/activate
    
    # 升级pip
    pip install --upgrade pip
    
    # 安装依赖
    pip install -r requirements.txt
    log_success "依赖包安装完成"
}

# 创建目录结构
create_directories() {
    log_info "创建目录结构..."
    
    directories=(
        "logs"
        "cache"
        "data"
        "backups"
        "ssl"
        "config/backup"
    )
    
    for dir in "${directories[@]}"; do
        mkdir -p "$dir"
        log_success "创建目录: $dir"
    done
}

# 生成配置文件
generate_config() {
    log_info "生成配置文件..."
    
    # 复制示例配置
    if [ ! -f "config/webdav_proxy.yaml" ]; then
        cp config/webdav_proxy.yaml config/webdav_proxy.yaml.example 2>/dev/null || true
        log_success "配置文件已生成: config/webdav_proxy.yaml"
    fi
    
    # 生成JWT密钥
    if ! grep -q "your-super-secret-jwt-key" config/webdav_proxy.yaml; then
        JWT_KEY=$(openssl rand -base64 32)
        sed -i "s/your-super-secret-jwt-key-change-in-production/$JWT_KEY/g" config/webdav_proxy.yaml
        log_success "JWT密钥已生成"
    fi
    
    # 创建systemd服务文件
    create_systemd_service
}

# 创建systemd服务
create_systemd_service() {
    log_info "创建systemd服务..."
    
    SERVICE_FILE="/etc/systemd/system/webdav-proxy.service"
    
    cat > "$SERVICE_FILE" << EOF
[Unit]
Description=WebDAV Proxy Service
After=network.target redis.service
Requires=network.target

[Service]
Type=simple
User=webdav
Group=webdav
WorkingDirectory=$(pwd)
Environment=PATH=$(pwd)/venv/bin
Environment=PYTHONPATH=$(pwd)
ExecStart=$(pwd)/venv/bin/python src/webdav_proxy.py
ExecReload=/bin/kill -HUP \$MAINPID
Restart=always
RestartSec=10

# 安全设置
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$(pwd)

# 日志
StandardOutput=journal
StandardError=journal
SyslogIdentifier=webdav-proxy

[Install]
WantedBy=multi-user.target
EOF

    log_success "systemd服务文件已创建: $SERVICE_FILE"
}

# 安装Redis
install_redis() {
    log_info "安装Redis缓存服务..."
    
    # 检查Redis是否已安装
    if command -v redis-server &> /dev/null; then
        log_warning "Redis已安装"
        return
    fi
    
    # 安装Redis
    if command -v apt-get &> /dev/null; then
        sudo apt-get update
        sudo apt-get install -y redis-server
    elif command -v yum &> /dev/null; then
        sudo yum install -y redis
    else
        log_error "不支持的包管理器"
        exit 1
    fi
    
    # 启动Redis服务
    sudo systemctl enable redis
    sudo systemctl start redis
    
    log_success "Redis安装完成"
}

# 创建系统用户
create_user() {
    log_info "创建系统用户..."
    
    if ! id "webdav" &>/dev/null; then
        sudo useradd --system --shell /bin/false --home /var/lib/webdav-proxy --create-home webdav
        log_success "用户webdav创建完成"
    else
        log_warning "用户webdav已存在"
    fi
    
    # 设置文件权限
    sudo chown -R webdav:webdav .
    sudo chmod 755 .
    sudo chmod -R 644 config/
    sudo chmod 600 config/webdav_proxy.yaml
}

# 设置防火墙
setup_firewall() {
    log_info "配置防火墙..."
    
    # 检查UFW
    if command -v ufw &> /dev/null; then
        sudo ufw allow 8000/tcp comment "WebDAV Proxy"
        sudo ufw allow 8001/tcp comment "Prometheus Metrics"
        log_success "UFW防火墙规则已添加"
    elif command -v firewall-cmd &> /dev/null; then
        sudo firewall-cmd --permanent --add-port=8000/tcp
        sudo firewall-cmd --permanent --add-port=8001/tcp
        sudo firewall-cmd --reload
        log_success "FirewallD规则已添加"
    else
        log_warning "未检测到防火墙，请手动配置端口8000和8001"
    fi
}

# 主函数
main() {
    echo -e "${BLUE}========================================${NC}"
    echo -e "${BLUE}  WebDAV代理服务安装脚本${NC}"
    echo -e "${BLUE}========================================${NC}"
    
    # 检查是否为root用户
    if [ "$EUID" -eq 0 ]; then
        log_error "请不要使用root用户运行此脚本"
        exit 1
    fi
    
    check_system
    create_directories
    create_user
    install_dependencies
    generate_config
    install_redis
    setup_firewall
    
    echo -e "${GREEN}========================================${NC}"
    echo -e "${GREEN}  安装完成！${NC}"
    echo -e "${GREEN}========================================${NC}"
    echo -e "${YELLOW}下一步操作：${NC}"
    echo -e "1. 编辑配置文件: ${BLUE}vi config/webdav_proxy.yaml${NC}"
    echo -e "2. 启动服务: ${BLUE}sudo systemctl start webdav-proxy${NC}"
    echo -e "3. 检查状态: ${BLUE}sudo systemctl status webdav-proxy${NC}"
    echo -e "4. 查看日志: ${BLUE}sudo journalctl -u webdav-proxy -f${NC}"
    echo ""
    echo -e "访问地址:"
    echo -e "  WebDAV服务: ${BLUE}http://localhost:8000${NC}"
    echo -e "  监控指标: ${BLUE}http://localhost:8001/metrics${NC}"
}

# 脚本入口
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    main "$@"
fi