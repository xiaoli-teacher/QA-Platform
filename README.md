# QA Platform · 测试平台

面向个人测试与回归实践的前后端分离平台。将接口用例、多环境与变量链路、数据驱动场景、异步回归、定时执行、失败复跑和报告对比连接起来，减少重复准备与人工核对。支持 pytest、Python 脚本、协议测试，以及结合项目知识和测试 Skills 的 QA 助手。

推荐流程：创建项目与环境 → 导入或编写请求 → 补齐断言、契约和边界数据 → 执行前检查 → 套件回归 / CI → 对比报告并复核修复。AI 生成内容作为待审核草稿；仓库不提供业务系统账号或私人测试数据。

接口用例支持跨页选择、批量删除（归档并保留历史）、JSON 导出和 JSON/CSV/Markdown 文件导入。导出文件修改后可按 ID 与内容校验值更新本项目用例，冲突时拒绝覆盖；新增与更新均停用待核对。Markdown 文字测试点只提取基础接口与明确状态码，不能自动执行前置、等待或多次请求。

注册需管理员审核。普通账号仅访问自己创建的项目，管理员管理全部项目和全局变量；Python 与 pytest 执行仅管理员可用。当前未提供系统级代码沙箱、团队成员协作和 OCR。

## 一、技术栈与当前状态

| 层 | 技术选型 | 状态 |
|---|---|---|
| 前端展示层 | Vue 3 + Element Plus + Pinia + Vue Router + Vite | 已提供用例编辑、执行、报告、工作台和工具入口 |
| API 网关层 | Nginx（静态资源 + `/api` 反向代理） | ✅ 配置就绪（`deploy/nginx.conf`） |
| 业务服务层 | **FastAPI** + SQLAlchemy + Alembic | 提供认证、用例管理、执行、报告和统计 API |
| 异步任务层 | Celery + Redis（broker/backend） | 执行回归批次，保存步骤结果，支持心跳和定时调度 |
| 测试执行层 | httpx + pytest + socket / WebSocket | 执行 HTTP、单元测试和协议请求 |
| 基础设施层 | MySQL + Redis | docker-compose 提供本地服务配置 |

FastAPI 统一请求校验与 API 文档；MySQL 保存测试资产、权限与执行历史；SQLAlchemy 和 Alembic 分别处理数据访问与结构迁移。Celery 将长时间批量回归移出 API 请求，Redis 提供任务队列与结果后端。Vue 3 与 Element Plus 复用表单和报告组件。当前采用模块化单体与独立 Worker，保持个人维护成本可控。

## 二、项目结构

```
qa-platform/
├── docker-compose.yml        # MySQL 8 + Redis 7 一键起
├── deploy/
│   ├── nginx.conf            # 前端静态 + /api 反代
│   ├── qa-api.service        # FastAPI systemd 服务
│   ├── qa-worker.service     # Celery worker systemd 服务
│   ├── qa-backup.*          # MySQL 备份服务与定时器模板
│   └── server.env.production.example # 无真实凭证的生产配置模板
├── server/                   # 后端（FastAPI）
│   ├── app/
│   │   ├── main.py           # 应用工厂 + 生命周期
│   │   ├── core/             # config（pydantic-settings）/ security(JWT+bcrypt) / exceptions / response
│   │   ├── db/base.py        # 数据库引擎与 Session，项目运行使用 MySQL
│   │   ├── models/           # 项目、用例、环境、批次、报告与知识等 ORM 模型
│   │   ├── schemas/          # pydantic 请求/响应模型
│   │   ├── services/         # 请求执行、断言、变量解析、导入、报告对比和 LLM 等业务逻辑
│   │   └── api/v1/           # 业务路由，统一前缀 /api/v1
│   ├── worker/               # Celery 批量执行、心跳和定时调度
│   ├── migrations/           # Alembic 版本化迁移，包含基础业务表与新增数据集
│   ├── check_deployment.py   # 只读检查结构、迁移版本和任务链路
│   ├── manage_admin.py       # 本地初始化管理员与交互恢复密码
│   ├── mysql_backup.py       # MySQL 备份与向独立空库恢复
│   ├── run_regression.py     # CI 执行套件、导出报告与质量门禁
│   ├── tests/                # pytest 自动化测试，使用独立内存数据库
│   └── .env.example          # 开发配置模板，复制后填入本地凭证
└── web/                      # 前端（Vue 3）
    └── src/
        ├── api/              # axios 封装（统一错误提示、401 自动跳登录）
        ├── stores/           # Pinia（用户状态持久化）
        ├── router/           # 路由 + 登录守卫
        ├── layouts/          # 主布局（侧边菜单、用户下拉、改密弹窗）
        └── views/            # 用例编辑、任务调度、报告、知识问答和工具等页面
```

## 三、本地开发快速开始

需要 MySQL、Redis、Python、Node.js；已使用现有数据库时沿用其配置，不必再启动一套 Docker 服务。真实配置只写入根目录 `.env` 与 `server/.env`，均不进入 Git。根目录配置用于 Compose，后端固定读取 `server/.env`，两处账号密码应保持一致。

Windows PowerShell（长期服务分别开终端；均从项目根目录进入）：

```powershell
# 首次准备；已有 .venv 和 server/.env 时不要覆盖
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r server/requirements.txt
if (-not (Test-Path server/.env)) { Copy-Item server/.env.example server/.env }
# 编辑 server/.env，替换随机签名密钥及 MySQL、Redis 凭证后再运行
.\.venv\Scripts\python.exe -m alembic -c server/alembic.ini upgrade head
# 新库：交互创建管理员；已有账号去掉 --create
.\.venv\Scripts\python.exe server/manage_admin.py --username your_admin --create
.\.venv\Scripts\python.exe server/run_server.py
```

Worker 终端运行 `.\.venv\Scripts\python.exe server/run_worker.py`，Windows 自动选择 solo 池。前端终端执行 `Set-Location web`、`npm ci`、`npm run dev`。先确认 API 在 `127.0.0.1:8000` 启动，再打开前端提示的地址。端口冲突时先确认占用进程身份。

Linux / macOS 示例：

```bash
# 1. 基础设施（MySQL + Redis）
cp -n .env.infrastructure.example .env
# 填写独立的 MySQL、Redis 密码，已有数据卷使用原账号密码，不要删除数据卷。
docker compose up -d

# 2. 后端
cd server
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp -n .env.example .env
# 编辑 server/.env，填写 MySQL DATABASE_URL、随机 SECRET_KEY 和 Redis 连接
python -m alembic upgrade head # 建表
python manage_admin.py --username your_admin --create # 新库交互创建；已有账号去掉 --create
uvicorn app.main:app --reload  # http://127.0.0.1:8000  Swagger: /docs

# 3. Celery worker（批量回归和定时计划需要）
celery -A worker.celery_app worker --loglevel=info

# 4. 前端
cd ../web
npm ci
npm run dev                    # http://127.0.0.1:5173（/api 自动代理到 8000）
```

验证清单：
- 后端测试可用 `cd server && pytest -v`，覆盖认证、用例执行、变量链路、导入、回归和报告等流程
- Worker 链路：管理员登录后在工作台检查 Worker，确认在线
- 构建产物：`cd web && npm run build`（产物在 `web/dist`）

前端默认按 `package-lock.json` 使用 npm；若选择 pnpm，使用现有 `pnpm-lock.yaml` 并保持所用锁文件与 `package.json` 同步。后端依赖以 `server/requirements.txt` 为准，固定版本与当前回归验证环境对齐。

## 四、接口一览（/api/v1）

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | /auth/register | 提交申请，不返回 token；生产密码至少 12 位且包含字母与数字 |
| POST | /auth/login | 登录 → `{access_token, user}` |
| GET | /auth/me | 当前用户（需 Bearer Token） |
| PUT | /auth/password | 修改密码（校验原密码，新旧不能相同） |
| GET | /admin/users | 管理员分页查看申请和账号状态 |
| PATCH | /admin/users/{id}/review | 管理员通过、拒绝或停用账号，校验版本防止重复覆盖 |
| POST | /ops/celery-ping | 触发 Celery ping，验证 Redis + Worker 链路 |
| GET | /health | 健康检查（网关探活用） |

统一响应 `{"code": 0, "message": "ok", "data": ...}`；错误码语义：400 参数/业务错误、401 未登录或凭证失效、403 禁用、422 校验失败（带字段级 errors）。

## 五、部署到云服务器

前置：Linux、Docker Compose、Python、Node.js 与 Nginx。公网仅放行网站入口，管理端口限制来源，数据库和 Redis 不对公网开放。下面命令在项目根目录执行；填写真实域名并配置 HTTPS 后再开放给用户。

```bash
# 1. 将代码放入 /opt/qa-platform，配置基础设施
cd /opt/qa-platform
cp -n .env.infrastructure.example .env
# 编辑根目录 .env：填写三项独立密码。已有 MySQL 卷需要按数据库流程轮换密码，改环境变量不会自动改旧密码。
chmod 600 .env
docker compose config --quiet
docker compose up -d

# 2. 后端配置与迁移
cp -n deploy/server.env.production.example server/.env
# 编辑 server/.env：替换签名密钥、数据库/Redis 认证、HTTPS 域名及允许测试的目标。
# 独立生成密钥：python3 -c "import secrets; print(secrets.token_urlsafe(48))"
python3 -m venv server/venv
server/venv/bin/pip install -r server/requirements.txt
server/venv/bin/python -m alembic -c server/alembic.ini upgrade head
# 已有库指定本人账号；新库改用 --create 并交互输入强密码，避免公开注册抢占管理员账号。
server/venv/bin/python server/manage_admin.py --username your_admin
# 如需安全重置原密码，添加 --reset-password，不把密码写入命令参数。

# 3. 前端构建，再回到项目根目录
cd web && npm ci && npm run build
cd /opt/qa-platform

# 4. 配置服务账号读取配置文件的权限
sudo useradd --system --home /opt/qa-platform --no-create-home --shell /usr/sbin/nologin qa-platform
sudo chown root:qa-platform server/.env
sudo chmod 640 server/.env
sudo cp deploy/qa-api.service deploy/qa-worker.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now qa-api qa-worker
curl http://127.0.0.1:8000/health

# 5. Nginx：修改 server_name 后安装，代理限流配置位于 http 上下文
sudo cp deploy/nginx.conf /etc/nginx/sites-available/qa-platform
sudo ln -sf /etc/nginx/sites-available/qa-platform /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx

# 6. 配置真实域名 HTTPS 及自动续期
sudo apt install -y certbot python3-certbot-nginx && sudo certbot --nginx -d 你的域名
server/venv/bin/python server/check_deployment.py
```

生产启动会检查 MySQL、Redis 认证、签名密钥、前端 HTTPS 域名和 `ALLOWED_TEST_TARGETS`。目标列表填写精确 origin，例如 `https://test.example.com,http://10.0.0.8:8080`，不支持通配符。应用检查不能替代云防火墙：执行节点仍需限制云元数据及管理网络访问。自签名被测环境应安装受信 CA，HTTP 执行默认校验证书。

注册申请需审核通过才能登录。现有账号升级后也进入待审核，初始化的管理员从右上角账号菜单进入「账号审核」。普通账号只访问自己的项目和项目变量，管理员可管理全部项目及全局变量。没有所有者的旧项目归给本地初始化的管理员。账号停用、审核状态变更或修改密码后，旧凭证失效；不可用账号的后台批次也会停止执行。

脚本与 pytest 使用可终止的独立进程、最小环境变量和输出上限，执行入口仅管理员可用。这不是系统级沙箱；向不受信用户开放 Python 前必须使用受限执行节点。PDF 每进程最多 1 个转换、Python 与 AI 各最多 2 个并发；初始服务配置为 1 个 API Worker 和 2 个 Celery 并发，扩容前结合实际内存和目标系统承载能力验收。

MySQL 自动备份需要云主机安装 `mysqldump/mysql` 客户端。复制 `deploy/qa-backup.service` 和 `deploy/qa-backup.timer` 到 systemd 后启用 timer，每天北京时间 03:00 写入私有目录 `/var/lib/qa-backups`。成功备份后保留最近 14 天，仅清理本工具命名的到期文件，备份失败保留旧文件。应将备份同步到另一存储位置，并验证恢复；同机目录不能应对整机丢失。

```bash
# 安装备份单元前先确认客户端版本与备份账号权限
sudo cp deploy/qa-backup.service deploy/qa-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now qa-backup.timer
# 手动备份到已有目录；不在命令行传密码
server/venv/bin/python server/mysql_backup.py backup --directory /var/lib/qa-backups --keep-days 14
# 先创建并授权独立空库，只恢复自己生成的可信备份；禁止覆盖运行中的业务库
server/venv/bin/python server/mysql_backup.py restore --file /path/to/backup.sql --database qa_restore --confirm-database qa_restore
```

备份参数参考 [MySQL 官方手册](https://dev.mysql.com/doc/refman/8.4/en/mysqldump.html)，定时器使用 [systemd 的时区格式](https://www.freedesktop.org/software/systemd/man/latest/systemd.time.html)。自签名测试环境可通过服务环境变量 `SSL_CERT_FILE` 或 `SSL_CERT_DIR` 指定受信 CA；不要关闭证书校验。

上线验收包括浏览器完整流程、其他账号无法跨项目读取/修改/导出、服务重启恢复、定时任务、PDF 转换、日志保留、磁盘告警和备份恢复。现有部署检查覆盖结构、迁移和服务连通性，不能替代这些真实云环境验收。

## 六、后续路线图

- 数据集与生成用例之间的变更追踪，以及长期稳定性分析。
- 执行结果通知与更多 CI 使用示例。
- 团队使用阶段再扩展项目成员协作及受限代码执行节点；当前已包含账号审核与项目所有者隔离。

## 七、踩坑备忘

1. **passlib 与 bcrypt 版本**：passlib 1.7.4 要配 bcrypt 4.0.1（requirements 已锁），升到 bcrypt 4.1+ 会报 `__about__` 兼容警告。
2. **SQLite + FastAPI 多线程**：`check_same_thread=False` 必须加（`db/base.py` 已处理）；生产务必切 MySQL。
3. **JWT subject 必须是字符串**：`create_access_token(str(user.id))`，解回来再 int()。
4. **alembic render_as_batch**：SQLite 不支持 ALTER，env.py 已开 batch 模式，否则改表必炸。
5. **前端 401 拦截**：axios 拦截器统一处理 token 过期（清 storage + 跳登录），路由守卫兜底，两层配合。

## 数据库准备

Compose 会根据根目录 `.env` 创建 `qa_platform` 数据库与应用账号。使用已有 MySQL 时，由数据库管理员创建 UTF-8 数据库及仅访问该库的账号，使用独立强密码；随后配置 `server/.env` 并运行 Alembic。不要复制通用示例密码，也不要把数据库导出文件提交到仓库。


## QA 助手

登录后打开「AI 工作区 → QA 助手」，可维护项目知识库和测试 Skills，使用支持追问的智能问答。智能问答和用例输出复用 `server/.env` 的 `LLM_API_BASE`、`LLM_API_KEY`、`LLM_MODEL` 配置，并记录本轮使用的条目版本。

迁移链已包含平台业务表和测试数据集。新库及已有开发库均可在 `server` 目录运行 `python -m alembic upgrade head`。对已经存在的基础业务表，迁移检查必需列并补充缺少的索引。升级前按部署流程备份 MySQL，迁移回退会删除相应业务表。

MySQL 部署使用 `server/.env` 中的 `DATABASE_URL`。升级按「先备份、迁移、再重启 API 与 Worker」执行，不依赖开发模式的建表兜底更新结构。

使用步骤见 [新手操作手册](QA平台-新手操作手册.md#313-qa-助手)。

「测试工具」提供时间戳转换、JSON 工具和 PDF 转 Word。PDF 转换默认重建可编辑版式，同时提供页面图片和文字提取模式。新版报告分类由更新后的 Worker 写入，新部署需重启 Worker。

操作步骤见 [测试工具](QA平台-新手操作手册.md#314-测试工具)。

## 回归套件

在「任务调度」选择项目，可保存和排序接口用例套件，再手动执行或关联定时回归计划。批次逐条保存步骤结果，派发失败或 Worker 失联后仍可打开报告定位。

新提交批次会保存用例定义快照，固定请求模板、参数、断言和顺序。排队后编辑、停用或删除用例时，该批次按快照执行。复跑会使用复跑提交时的当前用例配置创建新快照。变量值在执行时解析，命名环境仍校验版本。升级前的批次按旧执行计划兼容处理。API 与 Worker 均需使用当前代码。[批次快照说明](QA平台-新手操作手册.md#批次用例快照)

升级前备份 MySQL，在 `server` 目录执行 `python -m alembic upgrade head`，然后重启 API 和 Worker。通用套件操作及业务示例见 [任务调度](QA平台-新手操作手册.md#310-任务调度)。

## 多环境执行

在「环境变量」可以为项目建立开发、测试和预发等命名环境，单条接口、批量执行、回归套件和定时计划均可选择目标环境。命名环境用例使用相对路径，报告会记录环境名和 Base URL。更新时先停止旧 Worker，待新版 API 和 Worker 均已启动后再提交任务。[博客环境操作示例](QA平台-新手操作手册.md#配置博客的开发和预发环境)

## 失败定位和复跑

在测试报告点击「排查失败」，可筛选失败和异常、展开执行证据、跳转到接口用例。保存了执行范围的失败批次可按原顺序和目标环境复跑，继续使用前置步骤和变量链路。每次复跑生成独立批次并关联原批次。[复跑说明](QA平台-新手操作手册.md#定位失败并复跑)

在测试报告点击「对比批次」，可以按用例查看新增失败、已恢复、仍未通过，以及仅一侧有结果的变化。复跑报告优先将原批次作为基准。[对比说明](QA平台-新手操作手册.md#对比两次回归结果)

在失败的接口结果或任务详情中可生成可编辑的 Markdown 缺陷草稿，核对复现信息后复制或下载。[缺陷草稿说明](QA平台-新手操作手册.md#从失败结果整理缺陷草稿)

在接口用例页打开「批量管理 → 选择用例」，可临时勾选并排序一批用例，确认目标环境后异步执行。[执行所选说明](QA平台-新手操作手册.md#临时执行所选用例)

「执行全部」和「执行所选」的确认窗会先检查已保存配置，标明缺失变量、链路依赖和请求格式问题。[执行前检查](QA平台-新手操作手册.md#执行前检查)

## OpenAPI 用例导入

在「接口用例 → 导入 → OpenAPI 文档」上传或粘贴 OpenAPI 3.x JSON，预览并勾选接口即可创建停用草稿。路径参数转换为平台变量，重复接口会跳过。核对草稿后，从现有接口用例、回归套件和定时计划执行。[导入操作说明](QA平台-新手操作手册.md#从-openapi-文档建用例)

针对单条现成请求，可在「接口用例 → 导入 → cURL 请求」预览方法、目标地址和请求内容，并填入未保存的用例草稿。[cURL 操作说明](QA平台-新手操作手册.md#从-curl-创建单条请求)

接口执行后可以从响应里勾选状态码、JSON 字段和常见响应头，直接生成断言草稿。[从响应生成断言](QA平台-新手操作手册.md#从响应生成断言)

同一入口还能为 JSON 字段添加变量提取规则，供回归批次中的下一条用例引用。[响应变量操作说明](QA平台-新手操作手册.md#从响应提取链路变量)

已保存用例可点「扩展场景 → 复制用例」生成停用副本，用于补充异常和边界场景。[复制用例](QA平台-新手操作手册.md#复制用例扩展测试场景)

在接口用例编辑器打开「扩展场景 → 数据驱动生成」，使用当前请求和断言作模板，上传或粘贴多组 JSON 数据，预览并勾选生成停用草稿。JSON 正文的完整占位符保留数字、布尔值、空值和对象等类型，相同场景及配置的重复提交会跳过。每次最多 100 组，模板和数据合计最多 1 MiB。[数据驱动生成](QA平台-新手操作手册.md#数据驱动生成用例)

用例生成、执行前检查和 HTTP 执行共用模板处理逻辑，支持 JSON 正文类型保留、转义、环境变量引用与动态断言。非法请求头会记录为配置异常。生成预览按本次场景名称筛选重复候选，减少读取无关用例。[变量与动态断言](QA平台-新手操作手册.md#使用变量与动态断言)

等于和不等于断言采用精确数值比较与 JSON 结构比较。用例列表使用分页摘要，选中后获取详情，跨页选择保留顺序。删除用例会归档定义并保留执行历史，项目执行历史入口可查看已有记录。排行榜按用例 ID 聚合，显示当前名称，归档后采用最近的历史名称。

列表 API 传入 `page` 时返回 `{total, page, page_size, items}`，每页最多 100 条，可按 `keyword` 和 `enabled` 筛选。未传 `page` 的调用保留列表返回形式，`summary=true` 可获取精简选项。部署本轮更新时先执行 `python -m alembic upgrade head`，新增归档字段和列表索引。

脚本和单元测试的「保存并运行」仅在保存成功后执行，失败时保留编辑内容供重试。加载详情、保存或执行期间锁定编辑和目标切换；列表刷新失败不会改变保存结果。单元测试结果按接口的 `result` 字段展示统计与输出。

AI 测试点转换会保留结构化请求头、查询参数和断言；旧测试点仅在预期状态码唯一明确时推导 HTTP 断言，不再默认所有场景为 200。缺少预期、认证配置或包含多次请求时会提示核对并保持草稿。同一同步回归或 Worker 批次复用 HTTP 客户端 Cookie，批次间不共享；单独点击不同用例不会继承上次 Cookie。匿名与登录场景应分套件，或显式使用空 Cookie 请求头。

展开同一弹窗中的「复用模板与数据」，可按项目保存、载入和更新模板与参数数据。保存更新需要当前版本号，旧页面会收到冲突提示。已生成用例独立维护。[复用数据集](QA平台-新手操作手册.md#保存和复用测试数据集)

## 接口契约与 CI 回归

接口断言支持「JSON 结构」，接受 JSON Schema 对象或 JSON 文本，校验整份 JSON 响应的类型、必填字段、嵌套对象与数组。支持文档内引用，契约随用例保存并出现在执行记录和报告中。[契约操作](QA平台-新手操作手册.md#校验-json-响应结构)

在「任务调度 → 回归套件」点击「CI 接入」，复制指定套件和当前环境的运行命令。`server/run_regression.py` 复用现有登录和异步套件接口，等待结果并导出 HTML 报告与 JSON 摘要。退出码 0 表示通过，1 表示质量门禁未通过，2 表示配置、请求或超时异常。凭证从 CI 环境变量读取。[CI 接入步骤](QA平台-新手操作手册.md#从-ci-运行回归套件)

摘要中的 `artifacts.complete` 标记报告文件是否已完整导出。文件采用原子替换，报告下载的临时网络错误会重试。可用 `--batch-id` 等待并重取已有批次报告，操作沿用原批次结果。[报告重取步骤](QA平台-新手操作手册.md#重取-ci-报告)

工作台的「部署检查」及 `python server/check_deployment.py` 可检查业务表、字段、索引、唯一约束、迁移版本、Redis 和 Worker。配置文件固定从 `server/.env` 读取，支持从项目根目录执行脚本。[部署验收](QA平台-新手操作手册.md#升级和检查部署)

## 浏览器回归

在 `web` 目录运行 `npm run test:browser`。测试覆盖数据集防丢失、保存后刷新异常、项目切换、cURL/OpenAPI 导入和登录失效。测试在独立的 5188 端口启动前端，使用模拟 API 隔离测试数据，结束后关闭测试服务。失败时的截图与跟踪记录保存在 `tmp/browser-tests/`。[Playwright 测试服务说明](https://playwright.dev/docs/test-webserver)

Windows 默认使用已安装的 Microsoft Edge。其他环境可安装 Playwright Chromium 后运行，或通过 `PLAYWRIGHT_CHANNEL` 指定已安装的浏览器通道。构建与浏览器测试需要安装 `devDependencies`，使用 `npm ci`；上线后由 Nginx 托管静态产物，无需部署 `node_modules`。

PDF 转 Word 的「可编辑版式」使用 `pdf2docx` 重建段落和表格。检测到大面积背景与文字叠放时，使用 PyMuPDF 提取文字并按阅读顺序重排段落。「页面图片」使用 `pypdfium2` 和 `Pillow`，仍是图片形式。复杂字体、扫描件和多栏版式无法保证还原，扫描文字需先做 OCR。依赖已列入 `server/requirements.txt`。转换进程最长运行 60 秒；Windows 工作文件位于 `D:\codex` 或其 `TEMP/TMP/TMPDIR` 子目录，Linux 使用服务临时目录，结束后清理。

页面图片模式优先保留纯图片页内的独立图片，复杂页面以最高 300 DPI 合成。嵌入 Word 前会裁去图片外围白边，保留图中内容在纸页上的原始位置和像素密度。启动 `server/run_server.py` 前会检查 8000 端口，防止旧后端占用端口后仍收到旧版参数校验。

## GitHub 发布与隐私

- `.gitignore` 排除真实环境配置及备份变体、数据库与 SQL 导出、私钥、IDE 设置、依赖缓存、运行数据和测试产物。只发布 `.env*.example` 等无真实凭证的模板；忽略规则不能清除已存在的提交历史，也不阻止人为强制添加文件。
- 上传前查看 `git status --short` 与 `git diff --cached --name-only`，不要上传简历、身份证明、业务 PDF、真实请求报告或生产测试数据。`web` 的环境变量会进入浏览器产物，不能放服务端密钥。
- 提交作者邮箱也会进入 Git 历史。需要隐藏私人邮箱时，使用 GitHub Settings → Emails 中给出的 noreply 地址配置 Git，用户名和邮箱自行填写。
- 已泄漏的真实密码或令牌应先撤销并更换，再清理历史；删除当前文件或加入忽略规则不能消除旧提交中的内容。参见 [GitHub 敏感数据清理说明](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)。
- 当前没有附加开源许可证。如需开源分发，先按 [GitHub 许可证说明](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository) 选择许可证，再添加 `LICENSE`。
