# 生产发布检查清单

同步生产前后按顺序执行，任一项不通过即停止并回滚。目标：生产始终是最纯净、可发布的版本。

## 一、同步前（本地）

1. 后端全量测试（必须先停本地 API，避免 pytest 写真实库）
   ```powershell
   .venv\Scripts\python.exe -m pytest -q
   ```
2. 前端全量测试与类型检查
   ```powershell
   npm run test -- --run
   npm run typecheck
   ```
3. 发布形态预检（构建产物 + 生产同款 nginx 规则，含"旧页面 + 新部署"场景）
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\verify_release_web.ps1
   ```
   必须看到 `发布形态预检通过`；出现 `FAIL` 不允许发布。
4. 迁移升降级往返（本地库副本）
   ```powershell
   .venv\Scripts\python.exe -m alembic downgrade -1
   .venv\Scripts\python.exe -m alembic upgrade head
   ```
5. 记录本地基线计数（会话 / 消息 / Run / 产物 / 报告），同步后与生产对比。

## 二、发布（服务器）

1. 备份：`/opt/zhixi/backups/<版本>-<日期>/`，含 `metadata.db`、`app-src`、`env`、`compose`、`nginx.conf`、镜像与容器清单、`SHA256SUMS`。
2. 打回滚镜像：`docker tag zhixi-chatbi-runtime:latest zhixi-chatbi-runtime:pre-<版本>`、`docker tag zhixi-chatbi-web:latest zhixi-chatbi-web:pre-<版本>`。
3. 上传并覆盖源码后重建，不要 `down -v`：
   ```bash
   cd /opt/zhixi/app/deploy
   docker compose build
   docker compose up -d --wait
   ```
4. 迁移在容器内执行，必须显式传库地址：
   ```bash
   docker compose exec -T api env METADATA_DATABASE_URL=sqlite+aiosqlite:////opt/zhixi/storage/metadata.db alembic upgrade head
   docker compose exec -T api env METADATA_DATABASE_URL=sqlite+aiosqlite:////opt/zhixi/storage/metadata.db alembic current
   ```

## 三、同步后（硬性验收）

1. 容器与迁移
   ```bash
   docker compose ps
   docker compose exec -T api env METADATA_DATABASE_URL=sqlite+aiosqlite:////opt/zhixi/storage/metadata.db alembic current
   ```
   三容器 healthy，迁移为 head。
2. 入口缓存头（必须是 no-store）
   ```bash
   curl -sI http://127.0.0.1:18080/login | grep -i cache-control
   ```
3. 现役 JS 长缓存
   ```bash
   curl -sI "http://127.0.0.1:18080/assets/$(ls /opt/zhixi/app/apps/web/dist/assets | grep -m1 '^index-')" | grep -i cache-control
   ```
   必须含 `immutable`。
4. 旧 chunk 自愈（必须 200 + JavaScript，不能是 404）
   ```bash
   curl -s -D - -o /tmp/stale.out "http://127.0.0.1:18080/assets/AdminConsole-legacy0000.js" | head -5
   grep -c "location.replace" /tmp/stale.out
   ```
5. 关键路由可达：`/`、`/login`、`/admin`、`/workspace`、`/enterprise`、`/api/health` 均为 200。
6. 浏览器实测：无缓存新会话 + 旧标签页各点一次"平台管理台"，均应进入 `/admin` 登录卡，控制台无 error。
7. 数据对比：会话 / 消息 / Run / 报告与同步前一致；新表（api_keys、策略、指标授权、MCP、定时任务）为空，确认没有测试数据进生产。

## 四、回滚

```bash
docker tag zhixi-chatbi-runtime:pre-<版本> zhixi-chatbi-runtime:latest
docker tag zhixi-chatbi-web:pre-<版本> zhixi-chatbi-web:latest
cd /opt/zhixi/app/deploy && docker compose up -d --wait
```

数据库回退：用备份的 `metadata.db` 覆盖 `/opt/zhixi/storage/metadata.db` 后重启 api。迁移本身是增量的，一般无需回退数据库；确需回退时先停 api，再覆盖。
