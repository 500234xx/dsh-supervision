# 工程准则

开发方与审查方共同遵守的实现铁律，与平台底座 `../dsh-web-intranet/docs/agents/engineering.md` 完全同标并针对「重点工作督办」细化落地。

1. **源头直改，严禁打补丁或留历史兼容层**：结构演进直接在源头模块重构（后端 `service/app/` 模块化、前端 `plugin/dsh-web-supervision/src/` 模块化，严禁退回单文件巨石），一次性连根清理被替代的旧接口、旧列、死组件与旧文案；禁止叠加双轨兼容分支、静默回退包装或 CSS 遮羞布。
2. **先对齐、先落档、后写码**：边界不清或存在多解时先用 `grilling` + `domain-modeling` 给推荐项对齐；拍板结论先通过 `/openspec-propose` 落入 `openspec/changes/`（重大取舍落 `docs/adr/`），验收后 `/openspec-archive-change` 合入 `openspec/specs/`，严禁凭对话记忆裸改。
3. **全链路贯通与文案同步清零**：任何功能或权限改动必须沿「后端鉴权/状态机/迁移 → 前端角色路由/表格/抽屉/空态与异常反馈 → 单元测试 → `pack_all_in_one.py` 打包 → 规格/架构/手册/`.docx`/督办助手知识库」一次走通；已清退概念（如 `周月报`、配合流转、`主要负责人` 特权、管理员默认兼专责）全仓代码与界面同步清零。
4. **四级复用优先级与纯业务应用解耦（严禁从 0 造轮子）**：优先复用宿主原生接缝与底座开放能力（`GET /api/idp/directory`、`${DSH_OPEN_API_URL}` 的 `/llm/v1` `/doc/extract` `/doc/convert` `/vision/ocr` `/collab/*`、`@dsh-web/ui` 青衡组件库）及成熟开源库（`openpyxl`、`python-docx`），本仓仅聚焦督办状态机、权责隔离与业务编排；严禁跨仓改底座代码、严禁直连底座表 SQL、严禁越界调 `/hub/api-ext/*`、严禁写底座 `action_log`。
5. **严禁硬编码与全参数动态可配**：严禁在源码、脚本或插件中硬编码域名/IP/端口、单位或部门简称字典、特定人员/组织 ID、模型二次回退名（如追加 `"dsh-default"`）或明文口令；环境与策略参数统一走环境变量或 `sup_settings` 在线配置（如部门简称 `GET/PUT /api/admin/org/dept-aliases`）。
6. **Fail-Loud 零兜底铁律与去噪传全文**：AI 纪要解析、OCR 识别、质检、问数与月报汇编调用遇超时、网络故障、视觉服务未配（`503`）或结构化输出异常时，必须直接返回清晰可读中文错误供用户重试，严禁正则硬切、默认部门/假日期填充或模板拼凑式假兜底；输入大模型前剥离内嵌 `data:image` 等噪音并传完整干净正文，严禁拍脑袋短截断。
7. **4 大标准角色无冲突叠加、平台管理员边界与写通道安全防线**：督办场景统一收敛为 `督办专责（含完整系统管理）`、`领导`、`部门负责人（含部门管理）`、`执行人` 4 类无冲突可叠加角色；底座 `platform_admin` 仅限 `系统管理` 兜底，严禁隐式赋予 `inspector` 业务特权；普通领导默认严格 `本人下达 ∪ 本人牵头`；配合部门全量纯只读；工作日历按 `view=cockpit|dept|todo|company` 严格隔离；所有写接口强制校验 `source == "browser"` + 同源 `Origin/Referer`；前端 `api.js` 对写操作与非 HTML 结构化 JSON 错误立即停止跨网关重放；上传/下载清洗文件名并对脚本型格式强制 `attachment` + `text/plain` + `nosniff` + `CSP sandbox`。
8. **青衡 2.0 统一交互与企业级表单五红线**：
   - **① 结构化表格录入**：类别选项、报告章节、部门简称映射等列表/键值配置一律用结构化可编辑表格或选择器，禁裸多行文本应付；
   - **② 短标签 + `?` 帮助气泡**：长句说明收纳至 `HelpTip`，不铺满界面主干；
   - **③ 平实自然中文与零原生控件**：清零 Emoji、规格章节号与原生 `<input type="file|checkbox|number">` / `<datalist>` / `window.confirm`，统一复用 `@dsh-web/ui` 与共享 `Pagination.jsx`（长列表全覆盖）；
   - **④ 焦点与中文 IME 零打断**：即时搜索与内联输入严格守护 `isComposing`；
   - **⑤ 视觉降噪与真实浏览器留痕**：警示统一采用琥珀橘色令牌，用户可见改动必须在真实浏览器按受影响角色走查留截图。
9. **开发后三道防线自动收尾与同域零重叠铁律**：开发完成后自动串联「① `verify.py fast --strict` 8 项静态与宿主硬门禁（含 `oxlint` `no-undef`/TDZ/Hooks + Cordis 严格 Proxy `host.js` + `build.mjs --check`） → ② `tools/rollout.py` 安全热更并刷新全部在线用户实例插件防半新半旧 → ③ 改动 `>=3` 文件/新功能自动派独立只读 `code-review` 盲审六维洁净度 + 涉及 UI/接口必做动作级真机点测（`0 console error` + `0 非预期 4xx/5xx`）」，严禁安装 Superpowers 等与现有 OpenSpec / Matt Pocock 重叠的外部元技能包。
