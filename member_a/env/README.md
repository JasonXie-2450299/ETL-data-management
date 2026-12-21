# A 组关系库环境与恢复

本机已用 WSL2 的 Ubuntu 26.04 LTS x86_64 普通用户建立单节点数据库。数据、日志、运行库和自动生成的认证文件保存在 Linux 家目录的 `~/.local/movies-a/`，不在项目、Git 或 OneDrive 中。没有更改系统软件源、系统服务或全局 shell 配置。这里的安装步骤只用于复现新实例，已有实例从下一节启动。

## 使用现有实例

在 Windows PowerShell 的 `member_a` 目录内运行。WSL 名为 Ubuntu，默认使用当初初始化数据库的普通账号。

```powershell
wsl.exe -d Ubuntu --exec /bin/bash -c '~/.local/movies-a/control.sh start'
wsl.exe -d Ubuntu --exec /bin/bash -c 'source ~/.local/movies-a/env.sh; gsql -X -At -v ON_ERROR_STOP=1 -f env/verify.sql'
wsl.exe -d Ubuntu --exec /bin/bash env/warehouse.sh ping
```

若数据库正在运行，start 只检查可访问性。关机、重启 WSL 或 Linux 进程退出后，再执行同一条 start。这里没有配置开机启动。只启动服务不会重新初始化或覆盖仓库。需要在完成查询和装载后安全停止时运行以下命令。

```powershell
wsl.exe -d Ubuntu --exec /bin/bash -c '~/.local/movies-a/control.sh stop'
```

如已进入 Ubuntu 终端，直接使用以下命令。gsql 从环境变量读取连接信息，`source` 不切换工作目录。

```bash
source "$HOME/.local/movies-a/env.sh"
"$MOVIES_HOME/control.sh" status
gsql -X -v ON_ERROR_STOP=1 -At -c 'SELECT version(), current_database();'
```

Python 应用由 `env/warehouse.sh` 在同一 Ubuntu 下启动。该入口读取 `env.sh` 并将 libpq 指向专属 Unix 套接字。普通用户通过本地 peer 认证，不需要把密码放在程序参数或配置仓库中。不要用 sudo 运行数据库命令，也不要把运行目录或认证文件打包分发。

## 从空的 WSL 普通账号复现

首次安装时从 `member_a` 目录执行。这些操作需要网络、Python 3、bash、dpkg-deb、tar 和 Ubuntu 的常用运行库。数据装载与查询另外按项目主 README 运行。

```powershell
wsl.exe -d Ubuntu --exec python3 -B env/fetch.py
wsl.exe -d Ubuntu --exec /bin/bash env/prepare.sh
wsl.exe -d Ubuntu --exec /bin/bash env/init.sh
wsl.exe -d Ubuntu --exec /bin/bash -c 'source ~/.local/movies-a/env.sh; gsql -X -At -v ON_ERROR_STOP=1 -f env/verify.sql'
```

1. `fetch.py` 从 [官方 openGauss PPA 的 jammy 软件清单](https://ppa.launchpadcontent.net/opengauss/opengauss/ubuntu/dists/jammy/main/binary-amd64/Packages.gz) 对应的 [amd64 软件包](https://ppa.launchpadcontent.net/opengauss/opengauss/ubuntu/pool/main/o/opengauss/opengauss_6.0.0~ubuntu22.04_amd64.deb) 进行分段下载。固定大小 85,214,928 字节，SHA-256 为 `954f1d790b0479fccfe60b64418cb4fb385830e729670ba1949e69a359ac90ed`。中断后可重跑。下载损坏时停止。
2. `prepare.sh` 检查摘要，仅用 `dpkg-deb -x` 和 tar 解压，不执行 deb 的用户创建和系统级安装脚本。本机运行库只有 libaio.so.1t64 时，在专属 compat 目录提供进程内的 libaio.so.1 名称。若 ldd 显示其他缺失项，须先解决对应依赖。
3. `init.sh` 调用 [gs_initdb](https://docs.opengauss.org/zh/docs/latest-lite/tool_and_commandreference/gs_initdb.html) 初始化 UTF-8、C locale 集群。管理员为当前 Linux 用户。脚本生成随机口令并以 0600 保存在 Linux 私有目录，处理首次启动的强制口令设置。已有数据库从 control.sh 恢复。不要删除 data 或修改其他数据库的认证规则。
4. [官方 deb 指南](https://docs.opengauss.org/zh/docs/latest/installation_guide/deb_installation.html) 列出的 Ubuntu 版本为 22.04。这里使用 Ubuntu 26.04 的实测兼容运行环境。PPA 包版本字符串为 6.0.0~ubuntu22.04，内置服务器和 gsql 的实际版本为 6.0.1 build e27495c8。报告中的运行版本以 SELECT version() 为准。

## 实测配置

| 项目 | 结果 |
|---|---|
| WSL 资源 | x86_64，约 7.6 GiB 内存、2 GiB 交换区 |
| 库、字符集、兼容性 | movies_a、UTF8、PG |
| 本机监听 | 127.0.0.1 的主端口 15432 与辅助端口 15433，无外部地址监听 |
| 认证 | 私有 socket 目录权限 0700，local peer，TCP 回环 sha256，password_encryption_type=2 |
| 时间和字符串 | UTC，standard_conforming_strings=on |
| 连接与缓存 | max_connections=40，shared_buffers=256 MiB |
| 进程与语句内存 | max_process_memory=3 GiB，work_mem=32 MiB，maintenance_work_mem=128 MiB |

`verify.sql` 只读执行并核对了版本、数据库、字符集、兼容模式、时区、监听地址、内存配置和字符串模式。脚本中的路径相对 Linux 的 HOME 解析，其他复现者无需使用本机的用户名。另有两条只读检查可在 Ubuntu 内执行。

```bash
source "$HOME/.local/movies-a/env.sh"
stat -c '%a %n' "$MOVIES_HOME" "$PGHOST" "$PGPASSFILE"
ss -ltn | grep -E ':1543[23]'
```

