# 跨境 SD-WAN 售前工作台

面向运营商客户经理的中文需求问卷。客户经理注册后可生成地区、带宽、出口 IP 建议和人民币月费，并查阅本人历史报价。管理员可在 **资费管理** 页面录入和启停各地区资费。访客可阅读业务明白纸和填写问卷，生成报价时需要登录。

## 用 Docker Hub 更新现有部署

发布者在 Docker Hub 创建 `sd-wan-survey` 仓库。在 GitHub 仓库的 **Settings → Secrets and variables → Actions** 添加秘密 `DOCKERHUB_TOKEN`。令牌需要目标仓库的读、写权限。然后在 **Actions → Publish to Docker Hub** 从 `main` 手动运行发布，输入 Docker Hub 用户名（默认 `leellama`）。流程把 amd64 和 arm64 镜像发布到 Docker Hub，可以拉取 `:latest` 或完整提交 SHA 标签。应用镜像包含运行应用所需的 Python 代码。需要保留源码可见性时，Docker Hub 仓库也应设为私有。

在应用服务器保留现有 Nginx 和 `.sdwan/` 配置，将 `deploy/dockerhub.sh` 复制到原 Nginx Compose 项目目录。私有 Docker Hub 镜像先在服务器登录一次，公开镜像可跳过登录。

```bash
docker login
bash dockerhub.sh docker.io/你的DockerHub用户名/sd-wan-survey:latest
```

更新脚本先拉取镜像，再更新现有 `survey` 服务并执行健康检查。沿用现有的登录密钥、SQLite 数据卷、域名、证书和续期命令。镜像和发布流程不包含 `tariffs.local.json`。后续更新运行同一条 `dockerhub.sh` 命令。

## 在线部署到现有 Nginx Compose 项目

适用于已运行的 LinuxServer.io Nginx 容器，Nginx 使用 Compose 的默认网络，宿主机目录绑定到容器的 `/config`，并已开放 80、443。先将新域名解析到服务器。以下命令从现有 Nginx 的 Compose 目录运行。已有仓库时，使用 `git -C sd-wan-survey pull --ff-only` 更新。若同名目录是解压的部署包，可以将 Git 仓库克隆到其他目录，保留原文件。

```bash
git clone https://github.com/vmlive/sd-wan-survey.git
bash sd-wan-survey/deploy/online.sh install survey.example.com admin@example.com
bash sd-wan-survey/deploy/online.sh admin
```

私有仓库需要在服务器上安装 GitHub CLI，并为当前部署用户登录一次。按提示在浏览器授权有仓库读取权限的 GitHub 账号：

```bash
gh auth login --hostname github.com --git-protocol https --web
gh auth setup-git --hostname github.com
```

完成后可使用同一登录会话拉取代码及下载私有 Releases，无需在部署命令中传入令牌。

脚本优先从 GitHub Releases 下载并校验与当前提交匹配的预构建镜像包（支持 amd64、arm64，包含 Certbot）。服务器可通过 GitHub 获取镜像包，无需在本地构建。如需离线安装，先下载同一提交、同一架构的镜像包，再以 `SDWAN_IMAGE_ARCHIVE=/路径/镜像包.tar.gz bash ... install ...` 安装。可通过 `SDWAN_BUILD_LOCAL=1` 显式使用本机构建。

脚本读取运行中的 Nginx 所属项目，生成独立的 Compose 配置启动 `survey`，使用项目默认网络，并为新域名创建站点、申请 Let's Encrypt 证书和验证 HTTPS。默认容器名为 `nginx`，其他名称可通过 `SDWAN_NGINX_CONTAINER` 指定。曾手动向原 Compose 添加 `survey` 或为该域名写过 Nginx 配置时，请沿用原部署方式，避免重复服务或域名。使用此脚本管理应用的 Compose 配置时，在更新 Nginx 项目时避免用 `--remove-orphans` 删除部署脚本启动的服务。

如持有正式资费，在同一目录运行：

```bash
bash sd-wan-survey/deploy/online.sh import-tariffs /安全目录/tariffs.local.json
```

首次验证续期：

```bash
bash sd-wan-survey/deploy/online.sh renew --dry-run
```

在现有项目目录定时运行同一命令，去掉 `--dry-run`。例如在系统 crontab 中设置 `17 3 * * * root cd /path/to/nginx-project && /bin/bash sd-wan-survey/deploy/online.sh renew`。证书由 Nginx 现有 `/config` 挂载保存，应用密钥在项目的 `.sdwan/runtime.env`，SQLite 数据在 `survey-data` 卷。升级时执行 `git -C sd-wan-survey pull --ff-only`，再执行同一条 `install` 命令。

## 在云主机上部署

需要 Docker Engine、Docker Compose 插件，以及启用 HTTPS 的域名和 Nginx。把本目录上传到服务器后，在项目目录执行以下命令。服务端口只映射到服务器的回环地址，由 Nginx 对外提供 HTTPS。

```bash
# 首次部署时生成并保存密钥，后续升级保留同一 .env。
if [ ! -e .env ]; then
  (umask 077; printf 'SECRET_KEY=%s\n' "$(openssl rand -hex 32)" > .env)
fi
docker compose up -d --build
# 如持有正式资费 JSON，将其放在当前目录，服务器上的路径可自行选择。
docker compose exec -T survey flask --app app import-tariffs /dev/stdin < tariffs.local.json
docker compose exec survey flask --app app create-admin
curl -fsS http://127.0.0.1:3000/health
```

管理员由上述命令交互创建，普通注册只能创建客户经理。使用独立的管理员邮箱和密码。项目内无初始管理员账号。正式资费应从本地 JSON 导入或在后台录入。导入会保留已维护的正式价格，并替换匹配地区的演示价格。可在后台更新价格、设置 AI 优化标识或停用地区。无正式资费文件时可跳过资费导入命令。

将以下配置放在已有证书的 HTTPS `server` 块中，并将 HTTP 重定向到 HTTPS。若服务器已有服务占用 3000，请同步更换 Compose 的主机端口和 Nginx 上游端口。

```nginx
location / {
    proxy_pass http://127.0.0.1:3000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-For $remote_addr;
}
```

执行 `sudo nginx -t` 和 `sudo systemctl reload nginx` 后，用 HTTPS 打开配置的域名。Compose 信任一层反向代理，应保持 3000 仅在回环地址监听。正式部署默认使用 Secure Cookie。

### 运行、升级与备份

- 查看状态和日志：`docker compose ps`、`docker compose logs -f survey`。
- 升级：上传新版源码后执行 `docker compose up -d --build`。保留 `.env` 和命名卷 `survey-data`。SQLite 数据库存放在容器的 `/app/instance/survey.sqlite3`。
- 备份：从在线数据库创建一致的 SQLite 快照，再复制到宿主机。命令在项目目录执行。

```bash
docker compose exec -T survey python -c 'import sqlite3; src = sqlite3.connect("/app/instance/survey.sqlite3"); dst = sqlite3.connect("/tmp/survey-backup.sqlite3"); src.backup(dst); dst.close(); src.close()'
docker compose cp survey:/tmp/survey-backup.sqlite3 ./survey-backup.sqlite3
docker compose exec -T survey rm /tmp/survey-backup.sqlite3
```

备份包含账户和客户需求，应按生产数据存放。单机 SQLite 部署适用于小型团队，同一个数据库卷应由同一台机器管理。

## 本地试用

适用 Python 3.12。在项目目录执行。以下环境变量仅用于本地 HTTP 试用。

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
export SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export COOKIE_SECURE=0
.venv/bin/flask --app app seed-demo
.venv/bin/flask --app app create-admin
.venv/bin/gunicorn --bind 127.0.0.1:3000 'app:create_app()'
```

浏览器访问本机 3000 端口。问卷的 **填写示例** 可快速体验。演示资费在报价与后台中有独立标记，管理员保存实际单价后该地区转为正式资费。若需要使用正式报价表，执行 `.venv/bin/flask --app app import-tariffs tariffs.local.json`。

## 推荐与价格规则

- 问卷分为应用场景、网络需求、出口 IP、合规初筛四步，应用场景支持直接多选。结果包含客户需求摘要、估算或复核建议与下一步待确认事项。
- 优先使用已指定的国家或地区；未指定时由市场匹配候选地区。多地同时落地或存在多站负载差异、私网互联、备用线路、时延目标时，交售前核对资源及价格。
- 带宽使用单站 Mbps，不分上下行。按单站峰值在线终端数和已选日常场景中较高的单台基准估算基础负载，再为会议、直播和集中上传预留流量，与实测带宽峰值取较高值，预留 25%，再对照客户最低带宽。自动报价最低 5 Mbps，按整数 Mbps 落在指定价格区间。
- 线路月费 = 单站带宽 × 国内接入点数 × 地区所在带宽区间单价。五档为 5–10、11–20、21–30、31–50、51–99 Mbps，导入价按本地资费 JSON 中的倍率计算，100 Mbps 起一案一议。
- 原生住宅 IP 按资费配置中的月度单价与数量计费，再加到线路费。AI 域名优化按地区资费标识展示。住宅 IP 属性、资源可用性和资料待运营商核实。
- 涉及相关数据且出境或本地化问题尚待核对时，保存需求并交合规复核。历史报价保留原资费和结果。
- 配置结果是售前估算，正式覆盖、线路及 IP 资源、SLA、设备费、开通费和税费由运营商确认。

### 资费文件格式

从仓库中的 `tariffs.example.json` 复制出 `tariffs.local.json`，填写线路倍率、住宅 IP 价格和地区组。每组的五个线路基础单价按带宽区间顺序填写。正式资费文件需要单独保管。
