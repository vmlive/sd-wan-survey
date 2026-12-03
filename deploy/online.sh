#!/usr/bin/env bash
set -euo pipefail

fail() { printf '%s\n' "$*" >&2; exit 1; }
usage() {
  cat <<'HELP'
在现有 Nginx Compose 项目目录执行：
  bash sd-wan-survey/deploy/online.sh install 域名 Let's-Encrypt邮箱
  bash sd-wan-survey/deploy/online.sh admin
  bash sd-wan-survey/deploy/online.sh import-tariffs 资费.json
  bash sd-wan-survey/deploy/online.sh renew [--dry-run]
HELP
}

action=${1:-help}
case "$action" in
  install) [[ $# -eq 3 ]] || { usage; exit 2; } ;;
  admin) [[ $# -eq 1 ]] || { usage; exit 2; } ;;
  import-tariffs) [[ $# -eq 2 && -r "$2" ]] || fail "请提供可读取的资费 JSON 文件。" ;;
  renew) [[ $# -eq 1 || ( $# -eq 2 && "$2" == --dry-run ) ]] || { usage; exit 2; } ;;
  help|-h|--help) usage; exit 0 ;;
  *) usage; exit 2 ;;
esac

project_dir=$(pwd -P)
state_dir="$project_dir/.sdwan"
source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
nginx=${SDWAN_NGINX_CONTAINER:-nginx}
command -v docker >/dev/null || fail "需要 Docker 和 Docker Compose 插件。"
docker compose version >/dev/null
inspect() { docker inspect --format "$1" "$nginx"; }

project=$(inspect '{{index .Config.Labels "com.docker.compose.project"}}')
working_dir=$(inspect '{{index .Config.Labels "com.docker.compose.project.working_dir"}}')
[[ -n "$project" && -d "$working_dir" && "$(cd -- "$working_dir" && pwd -P)" == "$project_dir" ]] ||
  fail "请进入正在运行的 Nginx 所属 Compose 项目目录。"
[[ "$(inspect '{{.State.Running}}')" == true ]] || fail "请先启动现有 Nginx 容器。"

IFS=, read -r -a files <<< "$(inspect '{{index .Config.Labels "com.docker.compose.project.config_files"}}')"
[[ ${#files[@]} -gt 0 ]] || fail "无法识别现有 Compose 文件。"
base=(docker compose --project-directory "$project_dir" -p "$project")
override="$state_dir/compose.yaml"
for file in "${files[@]}"; do
  [[ -r "$file" ]] || fail "无法读取原 Compose 文件：$file"
  if [[ "$file" != "$override" ]]; then base+=(-f "$file"); fi
done
export SDWAN_SOURCE_DIR="$source_dir"
compose() { "${base[@]}" -f "$override" "$@"; }

config_dir=$(inspect '{{range .Mounts}}{{if and (eq .Destination "/config") (eq .Type "bind")}}{{.Source}}{{end}}{{end}}')
[[ -n "$config_dir" && -d "$config_dir/nginx/site-confs" ]] ||
  fail "找不到 LinuxServer Nginx 的 /config 绑定目录。"

cert_dir="$config_dir/sdwan-letsencrypt"
acme_dir="$config_dir/sdwan-acme"
certbot() {
  local image=certbot/certbot:v4.0.0
  if docker image inspect sdwan-certbot:bundle >/dev/null 2>&1; then
    image=sdwan-certbot:bundle
  fi
  docker run --rm -v "$cert_dir:/etc/letsencrypt" -v "$acme_dir:/var/www/certbot" \
    "$image" "$@"
}

case "$action" in
  admin) compose exec survey flask --app app create-admin; exit ;;
  import-tariffs)
    compose exec -T survey flask --app app import-tariffs /dev/stdin < "$2"
    exit
    ;;
  renew)
    [[ -d "$cert_dir/renewal" ]] || fail "没有本脚本签发的证书。"
    shift
    certbot renew --quiet "$@"
    docker exec "$nginx" nginx -t
    docker exec "$nginx" nginx -s reload
    exit
    ;;
esac

domain=$2
email=$3
[[ "$domain" =~ ^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]([a-z0-9-]{0,61}[a-z0-9])?$ ]] ||
  fail "域名格式无效，请使用小写域名。"
[[ "$email" == *@*.* ]] || fail "请输入接收证书通知的邮箱。"
command -v flock >/dev/null || fail "需要 flock（通常由 util-linux 提供）。"
command -v openssl >/dev/null || fail "需要 openssl。"
command -v curl >/dev/null || fail "需要 curl。"

services=$("${base[@]}" config --services)
if [[ $'\n'"$services"$'\n' == *$'\nsurvey\n'* ]]; then
  fail "原 Compose 已有 survey 服务，请保留原服务并按 README 手工接入 HTTPS。"
fi
[[ "$(inspect '{{json .NetworkSettings.Networks}}')" == *"\"${project}_default\""* ]] ||
  fail "Nginx 未加入此项目的默认网络，请检查现有网络配置。"

mkdir -p -m 700 "$state_dir"
exec 9>"$state_dir/install.lock"
flock -n 9 || fail "已有部署正在运行。"
if [[ ! -e "$state_dir/runtime.env" ]]; then
  (umask 077; key=$(openssl rand -hex 32); printf 'SECRET_KEY=%s\n' "$key" > "$state_dir/runtime.env")
fi
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT

prepare_images() {
  local revision archive asset tag url
  revision=$(git -C "$source_dir" rev-parse HEAD) || fail "请从 GitHub 克隆最新版代码。"
  image="sdwan-survey-offline:$revision"
  if docker image inspect "$image" sdwan-certbot:bundle >/dev/null 2>&1; then return; fi
  archive=${SDWAN_IMAGE_ARCHIVE:-}
  if [[ -z "$archive" ]]; then
    case "$(uname -m)" in
      x86_64) asset=sdwan-images-linux-amd64.tar.gz ;;
      aarch64|arm64) asset=sdwan-images-linux-arm64.tar.gz ;;
      *) fail "当前架构暂无预构建镜像，可显式设置 SDWAN_BUILD_LOCAL=1 使用本机构建。" ;;
    esac
    tag="images-$revision"
    printf '从 GitHub 下载预构建镜像：%s\n' "$asset"
    if command -v gh >/dev/null && gh auth status --hostname github.com >/dev/null 2>&1; then
      gh release download "$tag" --repo vmlive/sd-wan-survey --dir "$scratch" \
        --pattern "$asset" --pattern "$asset.sha256" ||
        fail "镜像下载失败。请检查 GitHub CLI 账号是否有仓库读取权限，以及本次镜像是否已发布。"
    else
      url="https://github.com/vmlive/sd-wan-survey/releases/download/$tag"
      curl -fLSs --retry 2 --connect-timeout 15 -o "$scratch/$asset.sha256" "$url/$asset.sha256" ||
        fail "无法匿名下载镜像。私有仓库请先用 gh auth login 登录，或用 SDWAN_IMAGE_ARCHIVE 指定本地镜像包。"
      curl -fLSs --retry 2 --connect-timeout 15 -o "$scratch/$asset" "$url/$asset"
    fi
    (cd "$scratch" && sha256sum -c "$asset.sha256")
    archive="$scratch/$asset"
  fi
  [[ -r "$archive" ]] || fail "无法读取镜像包：$archive"
  docker image load -i "$archive"
  docker image inspect "$image" sdwan-certbot:bundle >/dev/null ||
    fail "该镜像包与当前 Git 提交不匹配，请使用同一版本的镜像包和代码。"
}

if [[ "${SDWAN_BUILD_LOCAL:-0}" == 1 ]]; then
  image_config='build: "${SDWAN_SOURCE_DIR:?请通过 deploy/online.sh 运行}"'
  up_flags=(--build)
else
  prepare_images
  image_config="image: $image"
  up_flags=(--no-build --pull never)
fi
cat > "$override" <<YAML
services:
  survey:
    $image_config
    env_file:
      - .sdwan/runtime.env
    environment:
      TRUST_PROXY: "1"
    volumes:
      - survey-data:/app/instance
    restart: unless-stopped

volumes:
  survey-data:
YAML

site="$config_dir/nginx/site-confs/sdwan-$domain.conf"
marker="# Managed by sd-wan-survey/deploy/online.sh"
if [[ -e "$site" ]]; then
  [[ "$(head -n 1 "$site")" == "$marker" ]] || fail "站点文件已存在，请检查：$site"
else
  nginx_config=$(docker exec "$nginx" nginx -T 2>&1)
  if awk -v domain="$domain" '
      { sub(/#.*/, ""); gsub(/;/, " "); }
      $1=="server_name" { for (i=2; i<=NF; i++) if ($i==domain) found=1; }
      END { exit !found; }
    ' <<< "$nginx_config"; then
    fail "Nginx 中已存在 $domain 的站点配置，请先将该域名留给一个站点。"
  fi
fi

compose config --quiet
compose up -d "${up_flags[@]}" --wait --wait-timeout 90 survey
docker exec "$nginx" curl --noproxy survey -fsS --max-time 5 http://survey:3000/health
printf '\n'

mkdir -p "$cert_dir" "$acme_dir/.well-known/acme-challenge"
write_site() {
  local config=$1
  if [[ -f "$site" ]]; then cp -p "$site" "$scratch/previous"; fi
  install -m 644 "$config" "$site.tmp"
  mv "$site.tmp" "$site"
  if ! docker exec "$nginx" nginx -t || ! docker exec "$nginx" nginx -s reload; then
    if [[ -f "$scratch/previous" ]]; then
      install -m 644 "$scratch/previous" "$site"
    else
      rm -f -- "$site"
    fi
    fail "站点配置加载失败，已恢复原配置文件。"
  fi
  rm -f -- "$scratch/previous"
}

render_http() {
  local response=$1
  cat <<NGINX
$marker
server {
    listen 80;
    server_name $domain;
    location ^~ /.well-known/acme-challenge/ { root /config/sdwan-acme; }
    location / { $response }
}
NGINX
}

fullchain="$cert_dir/live/$domain/fullchain.pem"
if [[ ! -s "$fullchain" ]]; then
  render_http 'return 404;' > "$scratch/http.conf"
  write_site "$scratch/http.conf"
  certbot certonly --webroot --non-interactive --agree-tos --email "$email" \
    -w /var/www/certbot --cert-name "$domain" -d "$domain"
fi

render_http "return 301 https://$domain\$request_uri;" > "$scratch/https.conf"
cat >> "$scratch/https.conf" <<NGINX
server {
    listen 443 ssl;
    server_name $domain;
    ssl_certificate /config/sdwan-letsencrypt/live/$domain/fullchain.pem;
    ssl_certificate_key /config/sdwan-letsencrypt/live/$domain/privkey.pem;
    location / {
        resolver 127.0.0.11 valid=30s;
        set \$sdwan_upstream survey:3000;
        proxy_pass http://\$sdwan_upstream;
        proxy_set_header Host \$host;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_set_header X-Forwarded-For \$remote_addr;
    }
}
NGINX
write_site "$scratch/https.conf"
curl -fsS --retry 4 --retry-all-errors --retry-delay 1 --max-time 10 "https://$domain/health"
printf '\n部署完成：https://%s\n' "$domain"
