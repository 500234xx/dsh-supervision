// 督办场景前端常量、状态色板、全局样式表与纯函数工具
export const NS = 'dsh-web-supervision';
export const PANEL_ID = 'dsh-web-supervision';
export const API = '/services/supervision/api/supervision';
export const PBASE = '/services/platform';

export const COLUMNS = [
    { key: 'assign_date', label: '交办时间' },
    { key: 'title', label: '任务内容' },
    { key: 'accept_criteria', label: '完成标准' },
    { key: 'lead_leader', label: '牵头领导' },
    { key: 'dept_name', label: '责任部门' },
    { key: 'assist_depts', label: '配合部门' },
    { key: 'deadline', label: '完成时限' },
    { key: 'progress', label: '完成情况' },
    { key: 'status', label: '完成状态' },
    { key: 'remark', label: '备注' },
];

export const BUILTIN_FIELDS = COLUMNS.map((c) => c.label);
export const FLOW_REQUIRED = ['任务内容', '责任部门', '完成时限', '完成状态'];
export const SOURCE_NAMES = {
    upload: '上传文件识别', sheet: '表格导入',
    manual: '手工新建', dept: '部门自行申报',
};
export const PERIOD_NAMES = { weekly: '周', monthly: '月', quarterly: '季' };
export const STAGE_SECTIONS = [
    ['completion', '完成销项'],
    ['change', '变更延期'],
    ['assess', '考核'],
];

export const STAGE_NAMES = {
    active: '已生效',
    archived: '已归档',
};

export const STAGE_TONES = {
    active: 'info',
    archived: 'muted',
};
export const STATUS_TONES = {
    '推进中': 'info', '已完成': 'ok',
    '延期': 'warn', '滞后': 'danger',
};
export const LINE_TONES = {
    active: 'info', done: 'ok',
};
export const REP_STATE_TONES = { open: 'warn', flow: 'info', done: 'ok' };
export const ASSESS_TONES = { flow: 'info', archived: 'muted', rejected: 'danger' };
export const CHANGE_TONES = { flow: 'info', approved: 'ok', rejected: 'danger' };
export const TODO_TONES = {
    directive: 'warn', mr_urge: 'warn', report_fill: 'info',
    report_approve: 'info', completion_approve: 'info',
    change_approve: 'info', assess_approve: 'warn', read: 'muted',
};

export const _dirUsersMap = {};
export function updateDirUsersMap(users) {
    for (const u of users || []) {
        if (u && u.username) _dirUsersMap[u.username] = u;
    }
}
export function uName(u) {
    if (!u) return '—';
    const info = _dirUsersMap[u];
    return info && info.real_name ? `${info.real_name}` : u;
}
export function fmtTime(s) {
    if (!s) return '';
    return String(s).replace('T', ' ').replace(/\.\d+.*$/, '').replace(/[+-]\d{2}:?\d{2}$/, '').trim().slice(0, 16);
}

export const ASSESS_STATE_NAMES = {
    flow: '考核审批中', archived: '已归档', rejected: '已退回',
};
export const CHANGE_STATE_NAMES = {
    flow: '审批中', approved: '已生效', rejected: '已退回',
};
export const REPORT_STATUS_OPTIONS = ['推进中', '已完成', '延期', '滞后'];
export const REPORT_STATE_NAMES = {
    open: '待填报',
    flow: '填报审批中',
    done: '已通过',
};
export const SCORE_OPTIONS = ['优秀', '良好', '合格', '未完成'];
export const LINE_STATUS_NAMES = {
    active: '填报中', done: '已完成',
};
export const CUSTOM_TYPE_NAMES = {
    text: '文本', number: '数字', date: '日期',
    select: '单选', user: '人员', dept: '部门',
};
export const CUSTOM_TYPES = Object.keys(CUSTOM_TYPE_NAMES);

export function levelValue(task, lv, i, deptNames) {
    if (lv.field === 'dept') return deptNames[task.dept_id] || '';
    return (task.classify && task.classify[i]) || '';
}

export const STEP_ROLE_NAMES = {
    dept_head: '部门负责人',
    lead_leader: '牵头领导',
    issue_leader: '下达领导',
    principal: '主要负责人',
};
export const STEP_STATUS_NAMES = {
    pending: '等待',
    active: '待审批',
    approved: '已通过',
    rejected: '已退回',
    read: '已阅',
    voided: '已作废',
};

export const CSS = `
/* 侧边栏右侧克制微角标（绝不遮挡左侧图标与标题文字） */
.dws-nav-badge{margin-left:auto;margin-right:4px;display:inline-flex;align-items:center;justify-content:center;
    height:17px;min-width:17px;padding:0 5.5px;border-radius:999px;
    background:rgba(201,53,43,.11);color:#C43228;font-size:11px;font-weight:600;line-height:1;
    font-variant-numeric:tabular-nums;flex-shrink:0;letter-spacing:0}
.dws-nav-dot{position:absolute;top:-1px;right:-2px;width:6px;height:6px;border-radius:50%;
    background:#C43228;box-shadow:0 0 0 1.5px var(--dsw-alias-bg-primary,#fff)}

/* 主画布：与 DSH 原生主视口纯白底色无缝融为一体，留足呼吸感 */
.dws-root{font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
    font-size:13px;line-height:1.58;color:var(--dsw-alias-label-primary,#182220);
    height:100%;overflow-y:auto;box-sizing:border-box;overscroll-behavior:contain;
    background:var(--dsw-alias-bg-primary,#FFFFFF);
    --dws-brand:#006B5B;--dws-brand-dark:#005447;--dws-brand-accent:#008270;
    --dws-brand-soft:#EEF6F4;--dws-brand-bd:#BDDAD4}
.dws-shell{max-width:1280px;margin:0 auto}
.dws-root::-webkit-scrollbar{width:6px;height:6px}
.dws-root::-webkit-scrollbar-thumb{background:rgba(24,34,32,.15);border-radius:999px}
.dws-root::-webkit-scrollbar-thumb:hover{background:rgba(24,34,32,.28)}
.dws-root *,.dws-drawer *{box-sizing:border-box}

/* 顶部标题区与一级下划线页签合并为清爽单层视觉，消除双横线割裂 */
.dws-pagehead{display:flex;align-items:center;justify-content:space-between;gap:16px;margin:0 0 8px;flex-wrap:wrap}
.dws-title{display:flex;align-items:center;gap:10px}
.dws-title h2{margin:0;font-size:19px;font-weight:600;line-height:1.3;color:#111B19;letter-spacing:-.01em}
.dws-sub{font-size:12px;color:#687673;display:inline-flex;gap:6px;align-items:center}
.dws-actions{display:flex;gap:8px;flex-wrap:wrap;align-items:center}

/* 统一按钮与表单圆角高度，消除混用违和感与文字换行 */
.dws-btn{height:32px;padding:0 14px;display:inline-flex;align-items:center;justify-content:center;gap:5px;
    border-radius:7px;font-size:12.5px;font-weight:500;font-family:inherit;white-space:nowrap;flex-shrink:0;
    border:1px solid #D5DFDC;background:#FFFFFF;color:#243330;cursor:pointer;
    transition:background .12s,border-color .12s,color .12s}
.dws-btn:hover:not(:disabled){border-color:var(--dws-brand);color:var(--dws-brand);background:var(--dws-brand-soft)}
.dws-btn:disabled{opacity:.48;cursor:not-allowed}
.dws-btn.pri{background:var(--dws-brand);border-color:var(--dws-brand);color:#FFFFFF}
.dws-btn.pri:hover:not(:disabled){background:var(--dws-brand-dark);border-color:var(--dws-brand-dark);color:#FFFFFF}
.dws-qa-form .dws-in{flex:1;min-width:0}
.dws-views{display:flex;gap:6px;flex-wrap:wrap;margin:0 0 18px;border-bottom:1px solid #E6ECEA}
.dws-view{display:inline-flex;align-items:center;gap:6px;padding:9px 12px;
    border:0;border-bottom:2px solid transparent;margin-bottom:-1px;
    background:transparent;cursor:pointer;font-family:inherit;font-size:13.5px;color:#5E6D6A;font-weight:500;
    transition:color .14s,border-color .14s}
.dws-view:hover{color:#111B19}
.dws-view.on{color:var(--dws-brand);border-bottom-color:var(--dws-brand);font-weight:600}

/* 统计指标条 */
.dws-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(125px,1fr));gap:0;margin:0 0 16px;
    border:1px solid #E5EBE9;border-radius:10px;background:#fff;overflow:hidden;
    box-shadow:0 1px 2px rgba(17,27,25,.025)}
.dws-stat{position:relative;display:flex;flex-direction:column;align-items:flex-start;gap:3px;
    padding:13px 18px;border:0;border-right:1px solid #EEF2F1;
    background:transparent;cursor:pointer;text-align:left;transition:background .12s;
    font:inherit;color:inherit}
.dws-stat:last-child{border-right:0}
.dws-stat:hover{background:#F8FBF9}
.dws-stat.on{background:var(--dws-brand-soft);box-shadow:inset 0 -2px 0 var(--dws-brand)}
.dws-stat-num{font-size:22px;font-weight:600;line-height:1.2;font-variant-numeric:tabular-nums;color:#111B19}
.dws-stat-num.bad{color:#C43228}
.dws-stat-num.warn{color:#B56A00}
.dws-stat-label{font-size:12px;color:#687673;font-weight:500}

/* 卡片与表格：去灰头、细边框、高透气度 */
.dws-toolbar{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:0 0 12px}
.dws-card{border:1px solid #E5EBE9;border-radius:10px;
    background:#fff;margin:0 0 16px;overflow:hidden;
    box-shadow:0 1px 2px rgba(17,27,25,.025)}
.dws-card-head{display:flex;align-items:center;gap:8px;padding:12px 18px;
    cursor:pointer;user-select:none;flex-wrap:wrap;border-bottom:1px solid #EEF2F1;
    background:#FFFFFF}
.dws-card-head.static{cursor:default}
.dws-card-title{font-weight:600;font-size:14px;color:#14201E}
.dws-card-body{padding:0 18px 16px}
.dws-count{font-size:11.5px;color:#5A6966;font-weight:500;font-variant-numeric:tabular-nums;
    background:#F1F5F4;padding:1.5px 8px;border-radius:999px}
.dws-caret{color:#788783;font-size:11px;transition:transform .15s;display:inline-block;width:12px}

/* 状态胶囊 */
.dws-pill{display:inline-flex;align-items:center;gap:4px;padding:1.5px 8px;border-radius:6px;
    font-size:11.5px;font-weight:500;line-height:18px;white-space:nowrap;border:1px solid transparent}
.dws-pill.muted{background:#F3F5F5;color:#586663;border-color:#E6EAE9}
.dws-pill.info{background:#EEF6F4;color:#006B5B;border-color:#CFE4DF}
.dws-pill.ok{background:#EDF8F1;color:#16794C;border-color:#C7E8D3}
.dws-pill.warn{background:#FEF7EA;color:#AC6600;border-color:#F4DFB6}
.dws-pill.danger{background:#FDF1F0;color:#C43228;border-color:#F4CECB}
.dws-code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:11.5px;
    background:#F2F5F4;color:#31403D;border-radius:5px;padding:1.5px 6px;white-space:nowrap}

/* 表单与轻按钮 */
.dws-lab{display:block;font-size:12px;color:#52615E;margin:0 0 5px;font-weight:500}
.dws-fld{margin:0 0 12px}
.dws-in{width:100%;height:32px;padding:4px 10px;border:1px solid #D5DFDC;border-radius:7px;
    background:#fff;color:#182220;font-size:12.5px;font-family:inherit;transition:border-color .12s,box-shadow .12s}
.dws-in:hover{border-color:#B8C8C4}
.dws-in:focus{outline:none;border-color:var(--dws-brand);box-shadow:0 0 0 2.5px rgba(0,107,91,.11)}
.dws-in.auto{width:auto}
.dws-in.sm{height:29px;padding:2px 8px;font-size:12px;border-radius:6px}
textarea.dws-in{height:auto;min-height:60px;padding:7px 10px;resize:vertical;line-height:1.58}
.dws-err{color:#C43228;font-size:12.5px;margin:8px 0;padding:8px 12px;background:#FDF1F0;
    border:1px solid #F4CECB;border-radius:7px}
.dws-mini{height:28px;padding:0 10px;display:inline-flex;align-items:center;justify-content:center;gap:4px;
    font-size:12px;font-weight:500;border:1px solid #D7E1DE;border-radius:6px;
    background:#fff;cursor:pointer;color:#263532;font-family:inherit;white-space:nowrap;
    transition:border-color .12s,background .12s,color .12s}
.dws-mini:hover:not(:disabled){border-color:var(--dws-brand);color:var(--dws-brand);background:var(--dws-brand-soft)}
.dws-mini:disabled{opacity:.5;cursor:not-allowed}
.dws-mini.pri{background:var(--dws-brand);color:#fff;border-color:var(--dws-brand)}
.dws-mini.pri:hover:not(:disabled){background:var(--dws-brand-dark);color:#fff}
.dws-chip-rm{border:0;background:transparent;color:inherit;opacity:.65;cursor:pointer;padding:0 2px;
    font-size:13px;line-height:1;border-radius:3px}
.dws-chip-rm:hover{opacity:1;background:rgba(0,0,0,.06)}

/* 表格 */
.dws-table{width:100%;border-collapse:collapse;font-size:12.5px}
.dws-table th{text-align:left;padding:10px 14px;font-size:12px;font-weight:600;
    color:#586764;border-bottom:1px solid #E8EEEC;background:#FAFCFB;white-space:nowrap}
.dws-table td{padding:10px 14px;border-bottom:1px solid #F0F4F3;vertical-align:middle;color:#1D2A27}
.dws-table tbody tr:last-child td{border-bottom:0}
.dws-row{cursor:pointer;transition:background .1s}
.dws-row:hover{background:#F7FAF9}
.dws-group td{background:#F6F9F8;font-weight:600;font-size:12.5px;border-bottom:1px solid #E6ECEA}
.dws-detail-td{background:#FAFCFB;padding:16px 18px;border-bottom:1px solid #E6ECEA}
.dws-late{color:#C43228;font-weight:500}
.dws-empty{padding:28px 20px;text-align:center;color:#74827F;font-size:13px}
.dws-attn{border:1px solid #F4CECB;border-left:3px solid #C43228;background:#FDF8F7;
    border-radius:8px;padding:11px 15px;margin:0 0 16px}
.dws-attn-title{font-weight:600;font-size:13px;display:flex;align-items:center;gap:6px;color:#C43228}
.dws-attn-item{font-size:12.5px;margin-top:6px;line-height:1.55;color:#2E3A38}
.dws-todo{display:flex;align-items:center;gap:10px;padding:9px 13px;
    border:1px solid #E8EEEC;border-radius:8px;margin-top:8px;
    font-size:13px;flex-wrap:wrap;background:#fff;transition:border-color .12s,background .12s}
.dws-todo:hover{border-color:var(--dws-brand-bd);background:#F9FCFB}
.dws-todo-text{flex:1;min-width:200px;line-height:1.5}
.dws-chip{display:inline-flex;align-items:center;gap:5px;border:1px solid #D5DFDC;
    border-radius:6px;padding:3px 10px;font-size:12.5px;cursor:pointer;user-select:none;
    background:#fff;margin:0 6px 6px 0;transition:border-color .12s,background .12s}
.dws-chip:hover{border-color:var(--dws-brand)}
.dws-chip.on{border-color:var(--dws-brand);background:var(--dws-brand-soft);color:var(--dws-brand);font-weight:500}
.dws-chip input{margin:0;accent-color:var(--dws-brand)}
.dws-kv{display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));
    gap:6px 16px;margin:10px 0;font-size:12.5px}
.dws-kv-k{color:#687673}
.dws-sec{display:flex;align-items:center;justify-content:space-between;gap:8px;
    font-size:13.5px;font-weight:600;margin:16px 0 10px;color:#14201E;flex-wrap:wrap}

/* 管理视图紧凑栅格 */
.dws-role-grid{display:grid;grid-template-columns:136px 1fr;gap:12px 16px;align-items:center;padding:14px 18px}
.dws-role-lbl{font-size:12.5px;font-weight:600;color:#243330}
.dws-role-sub{display:block;font-size:11px;font-weight:400;color:#788783;margin-top:1px}

/* 抽屉 */
.dws-drawer{position:fixed;top:0;right:0;bottom:0;width:480px;max-width:92vw;
    background:#fff;border-left:1px solid #DCE4E1;
    box-shadow:-8px 0 28px rgba(17,27,25,.09);z-index:1000;
    display:flex;flex-direction:column}
.dws-drawer.wide{width:800px}
.dws-drawer.mid{width:580px}
.dws-drawer-head{display:flex;align-items:center;justify-content:space-between;gap:10px;
    padding:15px 20px;border-bottom:1px solid #E8EEEC;background:#FFFFFF}
.dws-drawer-head h3{margin:0;font-size:15px;font-weight:600;color:#111B19}
.dws-drawer-body{flex:1;overflow-y:auto;padding:18px 20px}
.dws-drawer-foot{padding:12px 20px;border-top:1px solid #E8EEEC;background:#FAFCFB;
    display:flex;gap:8px;align-items:center}

/* 时间线与图表 */
.dws-tl{margin:8px 0 0;display:flex;flex-direction:column}
.dws-tl-item{position:relative;padding:0 0 11px 22px;margin-left:8px;
    border-left:2px solid #E2EAE8;font-size:12.5px}
.dws-tl-item:last-child{padding-bottom:2px}
.dws-tl-item:before{content:'';position:absolute;left:-6px;top:4px;width:9px;height:9px;
    border-radius:50%;background:#CBD5D2;border:2px solid #fff}
.dws-tl-item.done:before{background:#16794C}
.dws-tl-item.act:before{background:var(--dws-brand)}
.dws-tl-item.rej:before{background:#C43228}
.dws-tl-cm{color:#687673;margin-top:2px}
.dws-charts{display:grid;grid-template-columns:repeat(auto-fit,minmax(310px,1fr));gap:14px}
.dws-chart-card{min-width:0;border:1px solid #E5EBE9;border-radius:10px;padding:15px 18px;background:#fff;
    box-shadow:0 1px 2px rgba(17,27,25,.025)}
.dws-chart-head{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px;flex-wrap:wrap}
.dws-chart-title{font-weight:600;font-size:13.5px;color:#14201E;display:flex;align-items:center;gap:7px}
.dws-chart-dot{width:3px;height:13px;border-radius:2px;background:var(--dws-brand);display:inline-block}
.dws-cat-chips{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:6px}
.dws-cat-chip{display:inline-flex;align-items:center;gap:4px;padding:2.5px 9px;border-radius:6px;
    font-size:11.5px;cursor:pointer;border:1px solid #DCE4E1;background:#fff;
    color:#2C3B38;transition:border-color .12s,background .12s;user-select:none}
.dws-cat-chip:hover{border-color:var(--dws-brand)}
.dws-cat-chip.off{opacity:.45;text-decoration:line-through;background:#F4F6F6}

/* 领导驾驶舱 5 格指标条与分类卡 */
.dws-kpi-strip{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:0;
    margin:0 0 16px;border:1px solid #E5EBE9;border-radius:10px;background:#fff;overflow:hidden;
    box-shadow:0 1px 2px rgba(17,27,25,.025)}
.dws-kpi-cell{position:relative;padding:15px 18px;border:0;border-right:1px solid #EEF2F1;
    background:#fff;cursor:pointer;text-align:left;font:inherit;display:flex;flex-direction:column;gap:4px;
    transition:background .12s}
.dws-kpi-cell:last-child{border-right:0}
.dws-kpi-cell:hover{background:#F8FBF9}
.dws-kpi-cell.on{background:#EEF6F4;box-shadow:inset 0 -2px 0 var(--dws-brand)}
.dws-kpi-cell.lead{border-left:3px solid var(--dws-brand)}
.dws-kpi-lbl{font-size:12px;color:#687673;font-weight:500}
.dws-kpi-val{font-size:25px;font-weight:600;line-height:1.18;font-variant-numeric:tabular-nums;color:#111B19}
.dws-kpi-val.brand{color:var(--dws-brand)}
.dws-kpi-val.bad{color:#C43228}
.dws-kpi-val.warn{color:#B56A00}
.dws-kpi-sub{font-size:11.5px;color:#7E8C89;font-variant-numeric:tabular-nums}
.dws-cat-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:14px;margin:0 0 16px}
.dws-cat-card{border:1px solid #E5EBE9;border-radius:10px;padding:14px 16px;
    background:#fff;display:flex;flex-direction:column;gap:9px;transition:border-color .14s,box-shadow .14s;
    box-shadow:0 1px 2px rgba(17,27,25,.02)}
.dws-cat-card:hover{border-color:var(--dws-brand-bd);box-shadow:0 3px 10px rgba(0,107,91,.05)}
.dws-cat-card.on{border-color:var(--dws-brand);box-shadow:inset 0 2px 0 var(--dws-brand)}
.dws-cat-card-hd{display:flex;align-items:center;justify-content:space-between;gap:6px;cursor:pointer}
.dws-cat-card-nm{font-weight:600;font-size:13.5px;color:#14201E}
.dws-cat-items{display:flex;flex-direction:column;gap:5px}
.dws-cat-item{display:flex;align-items:center;gap:7px;padding:6px 9px;border-radius:6px;
    background:#F8FAFA;font-size:12.5px;cursor:pointer;border:1px solid transparent;transition:background .1s,border-color .1s}
.dws-cat-item:hover{border-color:#CBE2DD;background:#EEF6F4}
.dws-cat-item-t{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#1E2C29}
.dws-tabs-sm{display:inline-flex;gap:2px;background:#F1F5F4;padding:2px;border-radius:6px}
.dws-tabs-sm button{border:0;background:transparent;padding:3px 10px;border-radius:5px;font-size:12px;cursor:pointer;color:#5E6D6A;font-weight:500}
.dws-tabs-sm button.on{background:#fff;color:var(--dws-brand);font-weight:600;box-shadow:0 1px 2px rgba(0,0,0,.05)}

/* 右下角悬浮督办智能问答（浮窗） */
.dws-qa-fab{position:fixed;right:28px;bottom:24px;z-index:940;height:40px;padding:0 16px;
    border-radius:999px;border:1px solid rgba(0,84,71,.2);background:var(--dws-brand);color:#FFFFFF;
    font-size:13px;font-weight:600;font-family:inherit;display:inline-flex;align-items:center;gap:7px;
    cursor:pointer;box-shadow:0 6px 20px rgba(0,107,91,.24);transition:transform .14s,background .14s,box-shadow .14s}
.dws-qa-fab:hover{background:var(--dws-brand-dark);transform:translateY(-1px);box-shadow:0 8px 24px rgba(0,107,91,.3)}
.dws-qa-fab.open{background:#182422;border-color:#182422;box-shadow:0 4px 14px rgba(17,27,25,.2)}
.dws-qa-pop{position:fixed;right:28px;bottom:74px;width:420px;max-width:calc(100vw - 36px);
    max-height:min(560px,calc(100vh - 110px));background:#FFFFFF;border:1px solid #D8E3DF;
    border-radius:14px;box-shadow:0 16px 44px rgba(17,27,25,.16);z-index:950;
    display:flex;flex-direction:column;overflow:hidden}
.dws-qa-hd{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:13px 16px;
    border-bottom:1px solid #EBF0EE;background:#FAFCFB}
.dws-qa-body{flex:1;overflow-y:auto;padding:14px 16px;display:flex;flex-direction:column;gap:10px}
.dws-qa-foot{padding:11px 16px;border-top:1px solid #EBF0EE;background:#FFFFFF}
.dws-qa-presets{display:flex;gap:6px;flex-wrap:wrap}
.dws-qa-preset{padding:5px 11px;font-size:12px;border:1px solid #DCE5E2;border-radius:8px;
    background:#F8FAFA;color:#2B3B38;cursor:pointer;text-align:left;line-height:1.4;
    transition:border-color .12s,background .12s,color .12s}
.dws-qa-preset:hover:not(:disabled){border-color:var(--dws-brand);color:var(--dws-brand);background:var(--dws-brand-soft)}
.dws-qa-form{display:flex;gap:8px;align-items:center}
.dws-qa-ans{padding:12px 14px;background:#F8FBF9;border:1px solid #DCEAE6;
    border-left:3px solid var(--dws-brand);border-radius:8px;font-size:12.5px;line-height:1.68;color:#182220}
.dws-qa-ans ul{margin:6px 0;padding-left:18px}
.dws-qa-ans li{margin:3px 0}
.dws-qa-tasks{display:flex;gap:6px;flex-wrap:wrap;margin-top:9px;padding-top:9px;border-top:1px dashed #D8E5E1}
.dws-qa-task{display:inline-flex;align-items:center;gap:6px;padding:4px 9px;border-radius:6px;
    border:1px solid #D3E0DC;background:#fff;font-size:12px;color:#182220;cursor:pointer;max-width:100%}
.dws-qa-task:hover{border-color:var(--dws-brand);background:#EEF6F4;color:var(--dws-brand)}
.dws-qa-task-t{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}

/* 清爽五列主表与分类胶囊条 */
.dws-cat-tabs{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.dws-cat-tab{height:30px;padding:0 12px;border-radius:999px;border:1px solid #E0E7E5;
    background:#F8FAFA;color:#4E5E5B;font-size:12.5px;font-weight:500;font-family:inherit;
    display:inline-flex;align-items:center;gap:5px;cursor:pointer;transition:all .12s}
.dws-cat-tab:hover{border-color:var(--dws-brand-bd);color:#14201E;background:#fff}
.dws-cat-tab.on{background:var(--dws-brand);border-color:var(--dws-brand);color:#fff;font-weight:600}
.dws-cat-tab-n{font-size:11px;opacity:.82;font-variant-numeric:tabular-nums}
.dws-task-main{font-weight:500;color:#14201E;line-height:1.45;font-size:13px}
.dws-task-sub{display:flex;align-items:center;gap:6px;margin-top:3px;font-size:11.5px;color:#6E7D7A;flex-wrap:wrap}
.dws-task-prog{max-width:420px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#5D6C69}
.dws-backdrop{position:fixed;inset:0;background:rgba(17,27,25,.18);z-index:990}
.dws-notice-bar{display:flex;align-items:center;gap:10px;padding:9px 14px;margin:0 0 14px;
    border:1px solid #DCEAE5;border-radius:9px;background:#F7FBF9;font-size:12.5px;flex-wrap:wrap}

/* 组织树与其他辅助组件 */
.dws-tree{border:1px solid #E5EBE9;border-radius:8px;max-height:260px;overflow-y:auto;padding:6px;background:#FAFCFB}
.dws-tree-row{display:flex;align-items:center;gap:8px;padding:6px 10px;border-radius:6px;cursor:pointer;font-size:12.5px;transition:background .1s;border:1px solid transparent}
.dws-tree-row:hover{background:#EEF6F4}
.dws-tree-row.on{background:#E6F3EF;border-color:var(--dws-brand);font-weight:600;color:#004E42}
.dws-step-badge{display:inline-flex;align-items:center;justify-content:center;width:19px;height:19px;border-radius:5px;
    background:var(--dws-brand-soft);color:var(--dws-brand);font-size:11px;font-weight:600;flex-shrink:0}
.dws-pbar{height:5px;border-radius:999px;background:#E8EEEC;overflow:hidden;min-width:68px;flex:1}
.dws-pbar-fill{height:100%;border-radius:999px;background:var(--dws-brand);transition:width .25s}
.dws-cal{display:grid;grid-template-columns:repeat(7,1fr);gap:3px;font-size:12px;margin-top:4px}
.dws-cal-h{text-align:center;color:#687673;font-size:11px;padding:3px 0;font-weight:600}
.dws-cal-d{text-align:center;padding:6px 0;border-radius:6px;border:1px solid transparent}
.dws-cal-d.today{border-color:var(--dws-brand);font-weight:600;color:var(--dws-brand)}
.dws-cal-d.has{cursor:pointer;background:#FDF1F0;border-color:#F4CECB}
.dws-cal-d.has:hover{background:#FAE3E1}
.dws-cal-d.on{background:var(--dws-brand);color:#fff;border-color:var(--dws-brand)}
.dws-cal-n{font-size:10px;color:#C43228;font-weight:600;margin-left:2px}
.dws-cal-d.on .dws-cal-n{color:#fff}
.dws-info{font-size:12.5px;padding:8px 12px;margin:8px 0;border-radius:7px;
    background:#EEF6F4;border:1px solid #CFE4DF;color:#0E4E44}
.dws-directive{font-size:12.5px;padding:8px 12px;margin:8px 0;border-radius:7px;
    background:#FEF7EA;border:1px solid #F4DFB6;color:#7C4D00}
.dws-subcard{border:1px solid #E6ECEA;border-radius:8px;padding:12px 14px;margin-bottom:10px;background:#fff}
.dws-muted{color:#687673}
.dws-approve-group{border:1px solid #E5EBE9;border-radius:10px;padding:12px 16px;margin:0 0 12px;background:#fff}
.dws-approve-head{display:flex;align-items:center;gap:10px;cursor:pointer;user-select:none;flex-wrap:wrap}
.dws-rate{font-size:11.5px;color:var(--dws-brand);font-weight:600;font-variant-numeric:tabular-nums;
    background:#EEF6F4;border:1px solid #CFE4DF;border-radius:999px;padding:1px 8px}
.dws-steps-bar{display:flex;align-items:center;gap:10px;margin:0 0 12px;padding:8px 12px;
    background:#F8FAFA;border:1px solid #E6ECEA;border-radius:7px;font-size:12.5px;flex-wrap:wrap}
.dws-steps-bar .cur{color:var(--dws-brand);font-weight:600}
`;



export const LOCALE_MESSAGES = {
        zh: {
            panel: '督办', loading: '加载中…', createTask: '新建任务',
            stActive: '在办', stDue: '到期(周/月)',
            stOverdue: '超期', stDueReport: '本周应办',
            stTodo: '待办', stRead: '待阅',
            allCats: '全部类别', allStatus: '全部状态',
            batchApprove: '批量通过', reportRate: '本期上报',
            batchFailed: '以下未通过：',
            draftByAgent: '让智能体起草',
            attention: '需要关注', checks: '质检结果', checkOk: '无问题',
            mreports: '月报', mrIssue: '发起本期', mrOpen: '打开',
            mrSave: '保存',
            mrSubmit: '确认提交', mrReject: '退回',
            mrPlan: '计划转候选',
            exportWord: '导出 Word', exportLedger: '导出台账',
            similar: '相似任务', simConfirm: '确认', simDismiss: '排除',
            linked: '已绑定', linkedLatest: '已绑定任务的最新进展',
            cite: '引用', unlink: '解除', linkById: '任务编号或ID',
            linkAdd: '手工绑定',
            assessments: '考核记录', assessNote: '考核说明…',
            assessGo: '发起考核',
            directives: '历次要求', addDirective: '追加要求',
            directivePh: '给执行人的最新要求…',
            todoDirective: '新要求知晓', ack: '知晓',
            directiveBy: '最新要求',
            charts: '图表', chartDept: '各部门承办与办结率',
            chartCat: '各类别占比', chartTrend: '按时办结趋势',
            chartCal: '到期日历', chartTotal: '承办数',
            chartRate: '办结率', chartDue: '应办结',
            chartDoneOnTime: '按时办结',
            calWeekDays: '一,二,三,四,五,六,日',
            importLedger: '台账导入', importDoc: '文件识别',
            pickXlsx: '选择 Excel 台账', pickDoc: '选择 Word/PDF 文件',
            normPreview: '规整预览', normText: '文本预览',
            sheetCount: '张表',
            waitAgent: '已规整完成。让你的智能体读表交回候选，或直接等待。',
            refresh: '刷新', candidates: '候选任务表',
            colTitle: '任务内容', colDept: '责任部门',
            colAssist: '配合部门', colAssign: '交办时间',
            colClassify: '分类',
            colDeadline: '完成时限', colStatus: '完成状态',
            colPct: '进度%', colNote: '进展说明',
            addRow: '添加行', confirmImport: '确认导入',
            discardImport: '放弃',
            importDone: '已导入 ',
            category: '任务类别', assignDate: '交办时间', title: '任务内容',
            dept: '责任部门', pickDept: '选择部门', deptAdmin: '部门管理员',
            deptHead: '部门负责人', leadLeader: '牵头领导',
            issueLeader: '下达领导', principal: '主要负责人',
            executor: '执行人', deadline: '完成时限', remark: '备注', progress: '完成情况',
            submit: '提交', cancel: '取消',
            needLogin: '需要先登录平台', loginPlatform: '登录平台',
            myTodos: '待办', todoFill: '待落实', todoApprove: '待审批',
            code: '编号', seq: '流水号', stage: '环节', created: '创建',
            acceptCriteria: '完成标准', feedbackFreq: '反馈频率',
            feedbackFreqPh: '如：每周五',
            acceptSubmit: '落实并提交', approvalChain: '审批链',
            myStep: '轮到我审批', comment: '审批意见',
            approve: '通过', reject: '退回',
            todoReport: '待填报', due: '截止', late: '未按时反馈',
            currentReport: '本期填报', heldBy: '在办', reportContent: '填报内容',
            reportTitle: '本期填报', reportStatus: '完成状态',
            progressNote: '完成情况', progressPct: '形象进度%',
            delayNote: '延期情况', reportSubmit: '提交填报',
            todoRead: '待阅', markRead: '标为已阅',
            completionStage: '完成销项', score: '评分',
            pickScore: '选择评分',
            catAdmin: '类别配置', newCat: '新建类别', edit: '配置',
            disabled: '已停用', close: '关闭', save: '保存',
            catName: '类别名称', catCode: '编号前缀', catEnabled: '启用',
            showFields: '显示字段', requiredFields: '必填字段',
            sources: '允许来源', stageCfg: '环节审批步骤',
            reportPeriods: '填报周期', scoreOn: '完成时评分',
            genDay: '生成日', dueDay: '截止日', addPeriod: '加周期',
            addStep: '加步骤', kindApprove: '审批', kindRead: '查阅',
            levelsCfg: '分类层级', levelNamePh: '层级名称',
            levelCustom: '自填分类值', levelDept: '按责任部门',
            addLevel: '加层级', customFields: '自定义字段',
            cfLabelPh: '显示名称', cfRequired: '必填',
            cfOptionsPh: '选项，逗号分隔', addCustomField: '加字段',
            ctText: '文本', ctNumber: '数字', ctDate: '日期',
            ctSelect: '单选', ctUser: '人员', ctDept: '部门',
            uncategorized: '未分类', filterLabel: '筛选',
            allDepts: '各部门', assistDepts: '配合部门',
            declareTask: '部门申报', notIncluded: '未纳入督办',
            declOneDept: '申报须且只能选一个责任部门',
            includeInSup: '纳入督办',
            assistDept: '配合', assistNote: '补充进展',
            assistNotePh: '补充本部门进展（不走审批）',
            submitChange: '提交变更申请', newCriteria: '新完成标准',
            newDeadline: '新完成时限', changeReason: '申请理由',
            changeHistory: '变更记录', rejectReason: '退回意见',
            mrTplDefault: '默认模板', mrTplAdmin: '模板维护',
            mrTplNew: '新建模板', mrTplDisabled: '已停用',
            mrTplDisable: '停用', mrTplEnable: '启用',
            mrTplDel: '删除', mrTplName: '模板名',
            mrTplSecs: '章节（每行一个）',
            mrTplTable: '附表名',
            mrTplCols: '列名（逗号分隔）',
            mrTplCats: '限定类别（不选=全部）',
            mrTplAddTable: '加附表', mrTplRmTable: '删此表',
            noTasks: '暂无任务', clearFilter: '清除数字筛选',
            vWork: '办理', vApprove: '审批', vCockpit: '驾驶舱',
            vLedger: '台账', vManage: '管理', vMyTasks: '我执行的任务',
            introTitle: '还没有督办业务角色',
            introBody: '督办面板按业务角色发放视角。你当前没有挂任何督办角色——平台管理员在「管理」视图里分配部门与三角色、指派督办专责；分配后对方刷新面板即按新身份生效。',
            introEnter: '进入管理视图（分配部门与角色）',
            mOrgTop: '主要负责人与督办专责',
            mPrincipal: '主要负责人（公司级，一人）',
            mInspectors: '督办专责（可多人）', mAdd: '加入', mRemove: '移除',
            mDepts: '部门与三角色', mNewDept: '新建部门',
            mNewDeptPh: '新部门名称', mSaveRoles: '保存角色',
            mDeptAdmin: '部门管理员', mDeptHead: '部门负责人',
            mDeptLeader: '分管领导', mUnset: '（未设）',
            mDisabled: '已停用', mDisable: '停用', mEnable: '启用',
            mMembers: '成员', mUserDepts: '用户分部门',
            mMember: '成员', mDeptNow: '现属部门', mDeptTo: '调整到',
            mMove: '调整',
            fillPrior: '带入上期',
            mrUrge: '催办',
            mrUrgeTodo: '月报催办：',
            todoMrUrge: '月报催办',
            vLeadTasks: '我牵头的任务', vNone: '没有待审批件',
            vRateUp: '上报率', vBatchG: '收齐统一审', vApproveUnit: '件待审',
            meRoleInsp: '督办专责', meRoleDept: '部门管理员',
            meRoleHead: '部门负责人', meRoleMember: '成员',
        },
        en: {
            panel: 'Supervision', loading: 'Loading…', createTask: 'New task',
            stActive: 'Active', stDue: 'Due(w/m)',
            stOverdue: 'Overdue', stDueReport: 'Due this week',
            stTodo: 'To-do', stRead: 'To-read',
            allCats: 'All categories', allStatus: 'All states',
            batchApprove: 'Approve all', reportRate: 'Reported',
            batchFailed: 'Failed:',
            draftByAgent: 'Draft by agent',
            directives: 'Directives', addDirective: 'Add directive',
            directivePh: 'Latest directive for the executor…',
            todoDirective: 'New directive', ack: 'Ack',
            directiveBy: 'Directive',
            charts: 'Charts', chartDept: 'By dept & done rate',
            chartCat: 'By category', chartTrend: 'On-time trend',
            chartCal: 'Due calendar', chartTotal: 'Total',
            chartRate: 'Done rate', chartDue: 'Due',
            chartDoneOnTime: 'Done on time',
            calWeekDays: 'Mon,Tue,Wed,Thu,Fri,Sat,Sun',
            importLedger: 'Ledger import', importDoc: 'File import',
            pickXlsx: 'Pick xlsx ledger', pickDoc: 'Pick Word/PDF',
            normPreview: 'Normalized preview', normText: 'Text preview',
            sheetCount: 'sheets',
            waitAgent: 'Normalized. Let your agent read it and post candidates.',
            refresh: 'Refresh', candidates: 'Candidate tasks',
            colTitle: 'Title', colDept: 'Departments',
            colAssist: 'Assist', colAssign: 'Assigned',
            colClassify: 'Classify',
            colDeadline: 'Deadline', colStatus: 'Status',
            colPct: 'Pct%', colNote: 'Progress note',
            addRow: 'Add row', confirmImport: 'Confirm import',
            discardImport: 'Discard',
            importDone: 'Imported ',
            category: 'Category', assignDate: 'Assigned', title: 'Task',
            dept: 'Department', pickDept: 'Pick…', deptAdmin: 'Dept admin',
            deptHead: 'Dept head', leadLeader: 'Lead',
            issueLeader: 'Issued by', principal: 'Principal',
            executor: 'Assignee', deadline: 'Deadline', remark: 'Note', progress: 'Progress',
            submit: 'Submit', cancel: 'Cancel',
            needLogin: 'Platform sign-in required',
            loginPlatform: 'Sign in to platform',
            myTodos: 'My todos', todoFill: 'To fill', todoApprove: 'To approve',
            code: 'Code', seq: 'Seq', stage: 'Stage', created: 'Created',
            acceptCriteria: 'Acceptance criteria', feedbackFreq: 'Feedback freq.',
            feedbackFreqPh: 'e.g. every Friday',
            acceptSubmit: 'Submit acceptance', approvalChain: 'Approval chain',
            myStep: 'My turn to approve', comment: 'Comment',
            approve: 'Approve', reject: 'Return',
            todoReport: 'To report', due: 'Due', late: 'Late',
            currentReport: 'Current report', heldBy: 'With', reportContent: 'Reported',
            reportTitle: 'Report', reportStatus: 'Status',
            progressNote: 'Progress', progressPct: 'Progress %',
            delayNote: 'Delay reason', reportSubmit: 'Submit report',
            todoRead: 'To read', markRead: 'Mark read',
            completionStage: 'Completion', score: 'Score',
            pickScore: 'Pick score',
            catAdmin: 'Categories', newCat: 'New category', edit: 'Config',
            disabled: 'Disabled', close: 'Close', save: 'Save',
            catName: 'Name', catCode: 'Code prefix', catEnabled: 'Enabled',
            showFields: 'Shown fields', requiredFields: 'Required',
            sources: 'Sources', stageCfg: 'Stage steps',
            reportPeriods: 'Report periods', scoreOn: 'Score on completion',
            genDay: 'Gen day', dueDay: 'Due day', addPeriod: 'Add period',
            addStep: 'Add step', kindApprove: 'Approve', kindRead: 'Read',
            levelsCfg: 'Classify levels', levelNamePh: 'Level name',
            levelCustom: 'Custom value', levelDept: 'By department',
            addLevel: 'Add level', customFields: 'Custom fields',
            cfLabelPh: 'Label', cfRequired: 'Required',
            cfOptionsPh: 'Options, comma-separated', addCustomField: 'Add field',
            ctText: 'Text', ctNumber: 'Number', ctDate: 'Date',
            ctSelect: 'Select', ctUser: 'Person', ctDept: 'Dept',
            uncategorized: 'Uncategorized', filterLabel: 'Filter',
            allDepts: 'All departments', assistDepts: 'Assisting',
            assistDept: 'assisting', assistNote: 'Add note',
            assistNotePh: 'Supplement progress (no approval)',
            submitChange: 'Request change', newCriteria: 'New criteria',
            newDeadline: 'New deadline', changeReason: 'Reason',
            changeHistory: 'Change history', rejectReason: 'Rejection',
            mrTplDefault: 'Default template',
            mrTplAdmin: 'Templates', mrTplNew: 'New template',
            mrTplDisabled: 'disabled', mrTplDisable: 'Disable',
            mrTplEnable: 'Enable', mrTplDel: 'Delete',
            mrTplName: 'Template name',
            mrTplSecs: 'Sections (one per line)',
            mrTplTable: 'Table name',
            mrTplCols: 'Columns (comma-separated)',
            mrTplCats: 'Limit categories (none = all)',
            mrTplAddTable: 'Add table', mrTplRmTable: 'Remove table',
            mreports: 'Monthly reports', mrIssue: 'Issue period',
            mrOpen: 'Open', mrEdit: 'Start editing', mrEditing: 'editing',
            mrSave: 'Save', mrSubmit: 'Submit', mrReject: 'Return',
            mrBusy: 'is editing', mrPlan: 'Plan to candidates',
            exportWord: 'Export Word', exportLedger: 'Export ledger',
            similar: 'Similar tasks', simConfirm: 'Confirm',
            simDismiss: 'Dismiss', linked: 'Linked',
            linkedLatest: 'Latest progress of linked task',
            cite: 'Cite', unlink: 'Unlink', linkById: 'Task code or ID',
            linkAdd: 'Link manually',
            assessments: 'Assessments', assessNote: 'Assessment note…',
            assessGo: 'Launch assessment',
            attention: 'Needs attention',
            checks: 'QC results', checkOk: 'No issues',
            declareTask: 'Dept declaration',
            declOneDept: 'Declare exactly one responsible department',
            notIncluded: 'Not supervised', includeInSup: 'Include in supervision',
            noTasks: 'No tasks yet', clearFilter: 'Clear stat filter',
            vWork: 'My work', vApprove: 'Approvals', vCockpit: 'Cockpit',
            vLedger: 'Ledger', vManage: 'Manage', vMyTasks: 'Tasks I execute',
            introTitle: 'No supervision role yet',
            introBody: 'Panel views are granted by supervision business roles. This account has none — platform admins assign departments and roles in the Manage view; assignees get their views after a panel refresh.',
            introEnter: 'Open Manage view (assign departments & roles)',
            mOrgTop: 'Principal and inspectors',
            mPrincipal: 'Principal (company level, one)',
            mInspectors: 'Inspectors (multiple)', mAdd: 'Add',
            mRemove: 'Remove', mDepts: 'Departments and roles',
            mNewDept: 'New department', mNewDeptPh: 'New department name',
            mSaveRoles: 'Save roles', mDeptAdmin: 'Dept admin',
            mDeptHead: 'Dept head', mDeptLeader: 'Lead leader',
            mUnset: '(unset)', mDisabled: 'Disabled', mDisable: 'Disable',
            mEnable: 'Enable', mMembers: 'Members',
            mUserDepts: 'User departments', mMember: 'Member',
            mDeptNow: 'Current dept', mDeptTo: 'Move to', mMove: 'Move',
            fillPrior: 'Copy last',
            mrUrge: 'Urge',
            mrUrgeTodo: 'Monthly report due:',
            todoMrUrge: 'Report urge',
            vLeadTasks: 'Tasks I lead', vNone: 'Nothing to approve',
            vRateUp: 'Reported', vBatchG: 'Approve collected',
            vApproveUnit: 'to review',
            meRoleInsp: 'Inspector', meRoleDept: 'Dept admin',
            meRoleHead: 'Dept head', meRoleMember: 'Member',
        },
    };
