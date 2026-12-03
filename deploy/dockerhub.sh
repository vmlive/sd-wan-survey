#!/usr/bin/env bash
set -euo pipefail

fail() { printf '%s\n' "$*" >&2; exit 1; }

if [[ $# -ne 1 || "$1" == --help ]]; then
  printf '%s\n' '在现有 Nginx Compose 目录执行：bash dockerhub.sh 用户名/sd-wan-survey:latest'
  [[ $# -eq 1 ]] && exit 0
  exit 2
fi

image=$1
[[ "$image" =~ ^[a-z0-9][a-z0-9._-]*(:[0-9]+)?(/[a-z0-9][a-z0-9._-]*)+:[a-zA-Z0-9_][a-zA-Z0-9_.-]*$ ]] ||
  fail "请输入带标签的容器镜像，例如 docker.io/用户名/sd-wan-survey:latest。"
project_dir=$(pwd -P)
state_dir="$project_dir/.sdwan"
override="$state_dir/compose.yaml"
[[ -f "$state_dir/runtime.env" && -f "$override" ]] ||
  fail "请进入已部署 SD-WAN 的 Nginx Compose 项目目录。"

nginx=${SDWAN_NGINX_CONTAINER:-nginx}
inspect() { docker inspect --format "$1" "$nginx"; }
project=$(inspect '{{index .Config.Labels "com.docker.compose.project"}}')
working_dir=$(inspect '{{index .Config.Labels "com.docker.compose.project.working_dir"}}')
[[ -n "$project" && -d "$working_dir" && "$(cd -- "$working_dir" && pwd -P)" == "$project_dir" ]] ||
  fail "请进入正在运行的 Nginx 所属 Compose 项目目录。"

IFS=, read -r -a files <<< "$(inspect '{{index .Config.Labels "com.docker.compose.project.config_files"}}')"
base=(docker compose --project-directory "$project_dir" -p "$project")
for file in "${files[@]}"; do
  [[ -r "$file" ]] || fail "无法读取原 Compose 文件：$file"
  if [[ "$file" != "$override" ]]; then base+=(-f "$file"); fi
done

exec 9>"$state_dir/install.lock"
flock -n 9 || fail "已有部署正在运行。"
candidate=$(mktemp "$state_dir/dockerhub.XXXXXX.yaml")
trap 'rm -f -- "$candidate"' EXIT
awk -v image="$image" '
  /^    (build|image): / { print "    image: " image; count++; next }
  { print }
  END { if (count != 1) exit 1 }
' "$override" > "$candidate" ||
  fail "现有 SD-WAN 配置格式与部署脚本不匹配。"

docker pull "$image" || fail "镜像拉取失败，现有服务仍在使用原配置。"
"${base[@]}" -f "$candidate" config --quiet
"${base[@]}" -f "$candidate" up -d --no-build --pull never --wait --wait-timeout 90 survey
docker exec "$nginx" curl --noproxy survey -fsS --max-time 5 http://survey:3000/health
mv "$candidate" "$override"
printf '\n已更新 SD-WAN，继续使用原域名访问。\n'
