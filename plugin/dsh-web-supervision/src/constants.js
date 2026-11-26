// 智慧督办 2.0 前端常量、状态色板、国网绿浅色 + 大屏深蓝青指挥舱双主题样式与工具函数
export const NS = 'dsh-web-supervision';
export const PANEL_ID = 'dsh-web-supervision';
export const API = '/services/supervision/api/supervision';
export const PBASE = '/services/platform';

export const FIELD_META = [
    { key: 'standard', label: '完成标准', desc: '量化验收口径（1.2 执行人拟定）' },
    { key: 'progress_pct', label: '完成进度%', desc: '周期填报百分比与整单主办均值' },
    { key: 'dept_head', label: '部门负责人', desc: '承办/协办支线必经审核节点' },
    { key: 'lead_leader', label: '牵头领导', desc: '支线分管/牵头领导串行审核' },
    { key: 'issue_leader', label: '任务下达领导', desc: '全单收口终审与四档销项打分' },
];

export const FREQ_NAMES = {
    weekly: '按周（每周一推送，周日截止）',
    monthly: '按月（每月20日推送，月末截止）',
    quarterly: '按季（季末月20日推送，季末截止）',
};
export const FREQ_SHORT = {
    weekly: '按周',
    monthly: '按月',
    quarterly: '按季',
};

export const STAGE_NAMES = {
    pending_accept: '1.2 承接审批中',
    active: '2.1 在办推进中',
    archived: '已办结归档',
};
export const STAGE_TONES = {
    pending_accept: 'warn',
    active: 'info',
    archived: 'ok',
};

export const LINE_STATUS_NAMES = {
    pending_assign: '待指派执行人',
    pending_plan: '待拟定计划与相似绑定',
    pending_accept: '承接审核中',
    branch_approved: '待汇总终审',
    active: '在办定时填报',
    line_completed: '本部门已结项',
    archived: '已销项归档',
};
export const LINE_STATUS_TONES = {
    pending_assign: 'warn',
    pending_plan: 'warn',
    pending_accept: 'info',
    branch_approved: 'info',
    active: 'info',
    line_completed: 'ok',
    archived: 'muted',
};

export const STATUS_TONES = {
    '待承接': 'warn',
    '推进中': 'info',
    '已完成': 'ok',
    '延期': 'warn',
    '滞后': 'danger',
};

export const TODO_TONES = {
    directive: 'warn',
    mr_urge: 'warn',
    branch_assign: 'warn',
    branch_plan: 'warn',
    accept_approve: 'info',
    report_fill: 'info',
    report_approve: 'info',
    completion_approve: 'ok',
    change_approve: 'info',
    assess_approve: 'warn',
    read: 'muted',
};

export const TODO_KIND_NAMES = {
    directive: '最新要求待阅',
    mr_urge: '月报催办',
    branch_assign: '指派执行人',
    branch_plan: '拟定承接计划',
    accept_approve: '承接方案审批',
    report_fill: '周期进度填报',
    report_approve: '周期填报审核',
    completion_approve: '办结四档打分',
    change_approve: '任务变更审批',
    assess_approve: '任务考核审批',
    read: '抄送待阅',
};

export const REPORT_STATUS_OPTIONS = ['推进中', '已完成', '延期', '滞后'];
export const REPORT_STATE_NAMES = {
    open: '待填报',
    flow: '审核中',
    done: '已审结',
};
export const SCORE_OPTIONS = ['优秀', '良好', '合格', '未完成'];

export const ASSESS_STATE_NAMES = {
    flow: '考核审批中',
    archived: '考核已生效',
    rejected: '已退回',
};
export const ASSESS_TONES = { flow: 'info', archived: 'ok', rejected: 'danger' };

export const CHANGE_STATE_NAMES = {
    flow: '变更审批中',
    approved: '变更已生效',
    rejected: '已退回',
};
export const CHANGE_TONES = { flow: 'info', approved: 'ok', rejected: 'danger' };

export const CUSTOM_TYPE_NAMES = {
    text: '文本',
    number: '数字',
    date: '日期',
    select: '单选',
    user: '人员',
    dept: '部门',
};
export const CUSTOM_TYPES = Object.keys(CUSTOM_TYPE_NAMES);

export const STEP_ROLE_NAMES = {
    supervisor_head: '任务监管主任',
    dept_head: '部门负责人',
    lead_leader: '牵头领导',
    issue_leader: '任务下达领导',
    principal: '主要负责人',
};

export const STEP_STATUS_NAMES = {
    pending: '待前序审批',
    active: '当前待审',
    merged: '同人后置合并',
    approved: '已通过',
    rejected: '已退回',
    read: '已阅',
    voided: '已重置',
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
export function uNames(list) {
    const arr = Array.isArray(list) ? list.filter(Boolean) : (list ? [list] : []);
    if (!arr.length) return '—';
    return arr.map(uName).join(' → ');
}
export function fmtTime(s) {
    if (!s) return '';
    const raw = String(s).trim();
    if (/^\d{4}-\d{2}-\d{2}$/.test(raw)) return raw;
    const iso = /^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}/.test(raw) && !/[zZ]|[+-]\d{2}:?\d{2}$/.test(raw)
        ? `${raw.replace(' ', 'T')}Z`
        : raw.replace(' ', 'T');
    const dt = new Date(iso);
    if (!Number.isNaN(dt.getTime())) {
        try {
            return new Intl.DateTimeFormat('sv-SE', {
                timeZone: 'Asia/Shanghai',
                year: 'numeric',
                month: '2-digit',
                day: '2-digit',
                hour: '2-digit',
                minute: '2-digit',
                hour12: false,
            }).format(dt).slice(0, 16);
        } catch {
            // fallback below
        }
    }
    return raw.replace('T', ' ').replace(/\.\d+.*$/, '').replace(/[+-]\d{2}:?\d{2}$/, '').trim().slice(0, 16);
}

export const CSS = `
/* 侧边栏右侧克制微角标 */
.dws-nav-badge{margin-left:auto;margin-right:4px;display:inline-flex;align-items:center;justify-content:center;
    height:17px;min-width:17px;padding:0 5.5px;border-radius:999px;
    background:rgba(201,53,43,.11);color:#C43228;font-size:11px;font-weight:600;line-height:1;
    font-variant-numeric:tabular-nums;flex-shrink:0}
.dws-nav-dot{position:absolute;top:-1px;right:-2px;width:6px;height:6px;border-radius:50%;
    background:#C43228;box-shadow:0 0 0 1.5px var(--dsw-alias-bg-primary,#fff)}

/* 主画布：国网绿（#006B5B）企业清新底色 */
.dws-root{font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
    font-size:13px;line-height:1.56;color:var(--dsw-alias-label-primary,#182220);
    height:100%;overflow-y:auto;box-sizing:border-box;overscroll-behavior:contain;
    background:var(--dsw-alias-bg-primary,#FFFFFF);
    --dws-brand:#006B5B;--dws-brand-dark:#005447;--dws-brand-accent:#008270;
    --dws-brand-soft:#EEF6F4;--dws-brand-bd:#BDDAD4}
.dws-shell{max-width:1360px;margin:0 auto}
.dws-root::-webkit-scrollbar{width:6px;height:6px}
.dws-root::-webkit-scrollbar-thumb{background:rgba(24,34,32,.15);border-radius:999px}
.dws-root *,.dws-drawer *,.dws-modal *{box-sizing:border-box}

/* 顶部标题区与一级页签 */
.dws-pagehead{display:flex;align-items:center;justify-content:space-between;gap:14px;margin:0 0 8px;flex-wrap:wrap}
.dws-title{display:flex;align-items:center;gap:10px}
.dws-title h2{margin:0;font-size:19px;font-weight:600;line-height:1.3;color:#111B19;letter-spacing:-.01em}
.dws-sub{font-size:12px;color:#687673;display:inline-flex;gap:6px;align-items:center}
.dws-actions{display:flex;gap:8px;flex-wrap:wrap;align-items:center}

.dws-btn{height:32px;padding:0 14px;display:inline-flex;align-items:center;justify-content:center;gap:5px;
    border-radius:7px;font-size:12.5px;font-weight:500;font-family:inherit;white-space:nowrap;flex-shrink:0;
    border:1px solid #D5DFDC;background:#FFFFFF;color:#243330;cursor:pointer;
    transition:background .12s,border-color .12s,color .12s}
.dws-btn:hover:not(:disabled){border-color:var(--dws-brand);color:var(--dws-brand);background:var(--dws-brand-soft)}
.dws-btn:disabled{opacity:.48;cursor:not-allowed}
.dws-btn.pri{background:var(--dws-brand);border-color:var(--dws-brand);color:#FFFFFF}
.dws-btn.pri:hover:not(:disabled){background:var(--dws-brand-dark);border-color:var(--dws-brand-dark);color:#FFFFFF}
.dws-btn.danger{background:#FDF1F0;border-color:#F4CECB;color:#C43228}
.dws-btn.danger:hover:not(:disabled){background:#C43228;border-color:#C43228;color:#FFFFFF}

.dws-views{display:flex;gap:6px;flex-wrap:wrap;margin:0 0 14px;border-bottom:1px solid #E6ECEA}
.dws-view{display:inline-flex;align-items:center;gap:6px;padding:8px 12px;
    border:0;border-bottom:2px solid transparent;margin-bottom:-1px;
    background:transparent;cursor:pointer;font-family:inherit;font-size:13.5px;color:#5E6D6A;font-weight:500;
    transition:color .14s,border-color .14s}
.dws-view:hover{color:#111B19}
.dws-view.on{color:var(--dws-brand);border-bottom-color:var(--dws-brand);font-weight:600}

/* 统计指标条 */
.dws-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(125px,1fr));gap:0;margin:0 0 14px;
    border:1px solid #E5EBE9;border-radius:10px;background:#fff;overflow:hidden;
    box-shadow:0 1px 2px rgba(17,27,25,.025)}
.dws-stat{position:relative;display:flex;flex-direction:column;align-items:flex-start;gap:3px;
    padding:12px 16px;border:0;border-right:1px solid #EEF2F1;
    background:transparent;cursor:pointer;text-align:left;transition:background .12s;font:inherit;color:inherit}
.dws-stat:last-child{border-right:0}
.dws-stat:hover{background:#F8FBF9}
.dws-stat.on{background:var(--dws-brand-soft);box-shadow:inset 0 -2px 0 var(--dws-brand)}
.dws-stat-num{font-size:21px;font-weight:600;line-height:1.2;font-variant-numeric:tabular-nums;color:#111B19}
.dws-stat-num.bad{color:#C43228}
.dws-stat-num.warn{color:#B56A00}
.dws-stat-label{font-size:12px;color:#687673;font-weight:500}

/* 卡片与表格 */
.dws-toolbar{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:0 0 10px}
.dws-card{border:1px solid #E5EBE9;border-radius:10px;background:#fff;margin:0 0 14px;overflow:hidden;
    box-shadow:0 1px 2px rgba(17,27,25,.025)}
.dws-card-head{display:flex;align-items:center;gap:8px;padding:11px 16px;
    cursor:pointer;user-select:none;flex-wrap:wrap;border-bottom:1px solid #EEF2F1;background:#FFFFFF}
.dws-card-head.static{cursor:default}
.dws-card-title{font-weight:600;font-size:13.5px;color:#14201E}
.dws-card-body{padding:0 16px 14px}
.dws-count{font-size:11.5px;color:#5A6966;font-weight:500;font-variant-numeric:tabular-nums;
    background:#F1F5F4;padding:1.5px 8px;border-radius:999px}
.dws-caret{color:#788783;font-size:11px;display:inline-block;width:12px}

/* 状态胶囊 */
.dws-pill{display:inline-flex;align-items:center;gap:4px;padding:1.5px 8px;border-radius:6px;
    font-size:11.5px;font-weight:500;line-height:18px;white-space:nowrap;border:1px solid transparent}
.dws-pill.muted{background:#F3F5F5;color:#586663;border-color:#E6EAE9}
.dws-pill.info{background:#EEF6F4;color:#006B5B;border-color:#CFE4DF}
.dws-pill.ok{background:#EDF8F1;color:#16794C;border-color:#C7E8D3}
.dws-pill.warn{background:#FEF7EA;color:#AC6600;border-color:#F4DFB6}
.dws-pill.danger{background:#FDF1F0;color:#C43228;border-color:#F4CECB}
.dws-code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:11.5px;
    background:#F2F5F4;color:#263532;border-radius:5px;padding:1.5px 6px;white-space:nowrap;font-weight:600}

/* 表单与轻按钮 */
.dws-lab{display:block;font-size:12px;color:#52615E;margin:0 0 4px;font-weight:500}
.dws-fld{margin:0 0 11px}
.dws-in{width:100%;height:32px;padding:4px 10px;border:1px solid #D5DFDC;border-radius:7px;
    background:#fff;color:#182220;font-size:12.5px;font-family:inherit;transition:border-color .12s,box-shadow .12s}
.dws-in:hover{border-color:#B8C8C4}
.dws-in:focus{outline:none;border-color:var(--dws-brand);box-shadow:0 0 0 2.5px rgba(0,107,91,.11)}
.dws-in.auto{width:auto}
.dws-in.sm{height:28px;padding:2px 8px;font-size:12px;border-radius:6px}
textarea.dws-in{height:auto;min-height:60px;padding:7px 10px;resize:vertical;line-height:1.56}
.dws-err{color:#C43228;font-size:12.5px;margin:8px 0;padding:9px 12px;background:#FDF1F0;
    border:1px solid #F4CECB;border-radius:7px;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
.dws-mini{height:27px;padding:0 10px;display:inline-flex;align-items:center;justify-content:center;gap:4px;
    font-size:12px;font-weight:500;border:1px solid #D7E1DE;border-radius:6px;
    background:#fff;cursor:pointer;color:#263532;font-family:inherit;white-space:nowrap;
    transition:border-color .12s,background .12s,color .12s}
.dws-mini:hover:not(:disabled){border-color:var(--dws-brand);color:var(--dws-brand);background:var(--dws-brand-soft)}
.dws-mini:disabled{opacity:.5;cursor:not-allowed}
.dws-mini.pri{background:var(--dws-brand);color:#fff;border-color:var(--dws-brand)}
.dws-mini.pri:hover:not(:disabled){background:var(--dws-brand-dark);color:#fff}
.dws-mini.danger{border-color:#F4CECB;color:#C43228;background:#FDF1F0}
.dws-chip-rm{border:0;background:transparent;color:inherit;opacity:.65;cursor:pointer;padding:0 2px;
    font-size:13px;line-height:1;border-radius:3px}
.dws-chip-rm:hover{opacity:1;background:rgba(0,0,0,.06)}

/* 表格 */
.dws-table{width:100%;border-collapse:collapse;font-size:12.5px}
.dws-table th{text-align:left;padding:9px 13px;font-size:12px;font-weight:600;
    color:#586764;border-bottom:1px solid #E8EEEC;background:#FAFCFB;white-space:nowrap}
.dws-table td{padding:9px 13px;border-bottom:1px solid #F0F4F3;vertical-align:middle;color:#1D2A27}
.dws-table tbody tr:last-child td{border-bottom:0}
.dws-row{cursor:pointer;transition:background .1s}
.dws-row:hover{background:#F7FAF9}
.dws-late{color:#C43228;font-weight:600}
.dws-empty{padding:24px 18px;text-align:center;color:#74827F;font-size:12.5px}
.dws-attn{border:1px solid #F4CECB;border-left:3px solid #C43228;background:#FDF8F7;
    border-radius:8px;padding:10px 14px;margin:0 0 14px}
.dws-attn-title{font-weight:600;font-size:13px;display:flex;align-items:center;gap:8px;color:#C43228;flex-wrap:wrap}
.dws-todo{display:flex;align-items:center;gap:9px;padding:8px 12px;
    border:1px solid #E8EEEC;border-radius:8px;margin-top:7px;
    font-size:12.5px;flex-wrap:wrap;background:#fff;transition:border-color .12s,background .12s}
.dws-todo:hover{border-color:var(--dws-brand-bd);background:#F9FCFB}
.dws-todo-text{flex:1;min-width:190px;line-height:1.48}
.dws-chip{display:inline-flex;align-items:center;gap:5px;border:1px solid #D5DFDC;
    border-radius:6px;padding:2.5px 9px;font-size:12px;cursor:pointer;user-select:none;
    background:#fff;margin:0 6px 6px 0;transition:border-color .12s,background .12s}
.dws-chip:hover{border-color:var(--dws-brand)}
.dws-chip.on{border-color:var(--dws-brand);background:var(--dws-brand-soft);color:var(--dws-brand);font-weight:500}
.dws-chip input{margin:0;accent-color:var(--dws-brand)}
.dws-kv{display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:6px 16px;margin:8px 0;font-size:12.5px}
.dws-kv-k{color:#687673}
.dws-sec{display:flex;align-items:center;justify-content:space-between;gap:8px;
    font-size:13.5px;font-weight:600;margin:14px 0 8px;color:#14201E;flex-wrap:wrap}

/* 分区容器（上主办、下协办对称卡片） */
.dws-partition{border:1px solid #DCE7E4;border-radius:10px;background:#F9FCFB;margin:10px 0;overflow:hidden}
.dws-partition.coop{border-color:#E4E7EE;background:#FAFBFD}
.dws-partition-hd{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:9px 14px;
    background:#EEF6F4;border-bottom:1px solid #DCE7E4;font-weight:600;font-size:13px;color:#005447}
.dws-partition.coop .dws-partition-hd{background:#F1F4F9;border-bottom-color:#E4E7EE;color:#2E4057}
.dws-partition-bd{padding:10px 12px;display:flex;flex-direction:column;gap:10px}
.dws-branch-card{border:1px solid #E3ECE9;border-radius:8px;background:#FFFFFF;padding:12px 14px;
    box-shadow:0 1px 2px rgba(17,27,25,.02)}

/* 抽屉与弹窗（独立挂载至 body，显式重置文字与品牌色变量，杜绝大屏暗色模式继承导致白底浅字不可读） */
.dws-backdrop{position:fixed;inset:0;background:rgba(17,27,25,.32);z-index:990}
.dws-drawer{position:fixed;top:0;right:0;bottom:0;width:520px;max-width:94vw;
    font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
    font-size:13px;line-height:1.56;color:#182220;
    --dws-brand:#006B5B;--dws-brand-dark:#005447;--dws-brand-accent:#008270;
    --dws-brand-soft:#EEF6F4;--dws-brand-bd:#BDDAD4;
    background:#FFFFFF;border-left:1px solid #DCE4E1;
    box-shadow:-8px 0 28px rgba(17,27,25,.14);z-index:1000;
    display:flex;flex-direction:column}
.dws-drawer.wide{width:880px}
.dws-drawer.mid{width:640px}
.dws-drawer-head{display:flex;align-items:center;justify-content:space-between;gap:10px;
    padding:14px 20px;border-bottom:1px solid #E8EEEC;background:#FFFFFF;color:#111B19}
.dws-drawer-head h3{margin:0;font-size:15px;font-weight:600;color:#111B19}
.dws-drawer-body{flex:1;overflow-y:auto;padding:16px 20px;color:#182220;background:#FFFFFF}
.dws-drawer-foot{padding:11px 20px;border-top:1px solid #E8EEEC;background:#FAFCFB;color:#182220;
    display:flex;gap:8px;align-items:center;flex-wrap:wrap}

.dws-modal-mask{position:fixed;inset:0;background:rgba(12,20,18,.45);z-index:1100;
    display:flex;align-items:center;justify-content:center;padding:20px}
.dws-modal{width:760px;max-width:95vw;max-height:88vh;
    font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
    font-size:13px;line-height:1.56;color:#182220;
    --dws-brand:#006B5B;--dws-brand-dark:#005447;--dws-brand-accent:#008270;
    --dws-brand-soft:#EEF6F4;--dws-brand-bd:#BDDAD4;
    background:#FFFFFF;border-radius:12px;
    border:1px solid #D5E0DD;box-shadow:0 18px 48px rgba(0,0,0,.24);display:flex;flex-direction:column;overflow:hidden}
.dws-modal-hd{display:flex;align-items:center;justify-content:space-between;padding:12px 18px;border-bottom:1px solid #E8EEEC;font-weight:600;color:#111B19;background:#FFFFFF}
.dws-modal-bd{flex:1;overflow-y:auto;padding:16px 18px;color:#182220;background:#FFFFFF}

/* 时间线与审批链 */
.dws-tl{margin:6px 0 0;display:flex;flex-direction:column}
.dws-tl-item{position:relative;padding:0 0 9px 20px;margin-left:8px;border-left:2px solid #E2EAE8;font-size:12px}
.dws-tl-item:last-child{padding-bottom:2px}
.dws-tl-item:before{content:'';position:absolute;left:-5.5px;top:4px;width:9px;height:9px;
    border-radius:50%;background:#CBD5D2;border:2px solid #fff}
.dws-tl-item.done:before{background:#16794C}
.dws-tl-item.act:before{background:var(--dws-brand)}
.dws-tl-item.rej:before{background:#C43228}
.dws-tl-item.merged:before{background:#8A9996}
.dws-tl-cm{color:#687673;margin-top:2px}

/* 台账分类标签与主表辅助样式 */
.dws-cat-tabs{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.dws-cat-tab{height:29px;padding:0 11px;border-radius:999px;border:1px solid #E0E7E5;
    background:#F8FAFA;color:#4E5E5B;font-size:12px;font-weight:500;font-family:inherit;
    display:inline-flex;align-items:center;gap:5px;cursor:pointer;transition:all .12s}
.dws-cat-tab:hover{border-color:var(--dws-brand-bd);color:#14201E;background:#fff}
.dws-cat-tab.on{background:var(--dws-brand);border-color:var(--dws-brand);color:#fff;font-weight:600}
.dws-cat-tab-n{font-size:11px;opacity:.85;font-variant-numeric:tabular-nums}
.dws-task-eyebrow{display:flex;align-items:center;gap:6px;margin-bottom:4px;font-size:11.5px;color:#5E6E6B;flex-wrap:wrap}
.dws-task-main{font-weight:600;color:#111B19;line-height:1.46;font-size:13.2px}
.dws-task-sub{display:flex;align-items:center;gap:6px;margin-top:4px;font-size:11.5px;color:#6E7D7A;flex-wrap:wrap}
.dws-task-prog{max-width:420px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#5A6A67}
.dws-mini-pbar{height:4px;border-radius:999px;background:#E6EEEC;overflow:hidden;width:100%;max-width:128px;margin-top:5px}
.dws-mini-pbar-fill{height:100%;border-radius:999px;background:var(--dws-brand);transition:width .25s ease}
.dws-mini-pbar-fill.bad{background:#C43228}
.dws-mini-pbar-fill.ok{background:#16794C}

/* 搜索下拉选择器（替代原生粗糙 datalist） */
.dws-combo{position:relative;width:100%}
.dws-combo-caret{position:absolute;right:8px;top:50%;transform:translateY(-50%);pointer-events:none;color:#788783;font-size:10px}
.dws-combo-menu{position:absolute;left:0;right:0;top:calc(100% + 4px);max-height:190px;overflow-y:auto;
    background:#FFFFFF;border:1px solid #CFE0DC;border-radius:8px;box-shadow:0 8px 22px rgba(17,27,25,.12);
    z-index:1060;padding:4px}
.dws-combo-item{display:flex;align-items:center;justify-content:space-between;width:100%;text-align:left;
    border:0;background:transparent;padding:5.5px 9px;border-radius:6px;font-size:12px;font-family:inherit;
    color:#1D2B28;cursor:pointer;transition:background .1s}
.dws-combo-item:hover,.dws-combo-item.on{background:var(--dws-brand-soft);color:var(--dws-brand);font-weight:600}

/* 现代拖拽上传区（替代裸 input[type=file]） */
.dws-dropzone{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:11px 14px;
    border:1.5px dashed #BDD3CE;border-radius:9px;background:#F8FBF9;cursor:pointer;
    transition:border-color .15s,background .15s,box-shadow .15s;flex-wrap:wrap}
.dws-dropzone:hover,.dws-dropzone.drag{border-color:var(--dws-brand);background:#EEF6F4;box-shadow:0 0 0 3px rgba(0,107,91,.08)}
.dws-dropzone.sm{padding:6px 11px;border-radius:7px}
.dws-dropzone-main{display:flex;align-items:center;gap:8px;min-width:0}
.dws-dropzone-icon{width:26px;height:26px;border-radius:7px;background:#E2F0EC;color:var(--dws-brand);
    display:inline-flex;align-items:center;justify-content:center;font-size:13px;font-weight:700;flex-shrink:0}
.dws-dropzone.sm .dws-dropzone-icon{width:21px;height:21px;font-size:11.5px}

/* 详情抽屉顶部吸顶快速锚点栏 */
.dws-jump-bar{position:sticky;top:-16px;z-index:12;margin:-10px -4px 10px;padding:7px 8px;
    background:rgba(255,255,255,.94);backdrop-filter:blur(6px);border-bottom:1px solid #E6EEEC;
    display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.dws-jump-pill{height:24px;padding:0 10px;border-radius:999px;border:1px solid #DCE6E3;background:#F6FAF8;
    color:#3A4B48;font-size:11.5px;font-weight:500;font-family:inherit;cursor:pointer;transition:all .12s}
.dws-jump-pill:hover{border-color:var(--dws-brand);color:var(--dws-brand);background:var(--dws-brand-soft)}
.dws-notice-bar{display:flex;align-items:center;gap:10px;padding:8px 14px;margin:0 0 12px;
    border:1px solid #DCEAE5;border-radius:9px;background:#F7FBF9;font-size:12.5px;flex-wrap:wrap}
.dws-role-grid{display:grid;grid-template-columns:136px 1fr;gap:12px 16px;align-items:center;padding:14px 18px}
.dws-role-lbl{font-size:12.5px;font-weight:600;color:#243330}
.dws-role-sub{display:block;font-size:11px;font-weight:400;color:#788783;margin-top:1px}
.dws-tree{border:1px solid #E5EBE9;border-radius:8px;max-height:260px;overflow-y:auto;padding:6px;background:#FAFCFB}
.dws-tree-row{display:flex;align-items:center;gap:8px;padding:6px 10px;border-radius:6px;cursor:pointer;font-size:12.5px;border:1px solid transparent}
.dws-tree-row:hover{background:#EEF6F4}
.dws-tree-row.on{background:#E6F3EF;border-color:var(--dws-brand);font-weight:600;color:#004E42}
.dws-pbar{height:5px;border-radius:999px;background:#E8EEEC;overflow:hidden;min-width:68px;flex:1}
.dws-pbar-fill{height:100%;border-radius:999px;background:var(--dws-brand);transition:width .25s}
.dws-info{font-size:12.5px;padding:8px 12px;margin:8px 0;border-radius:7px;background:#EEF6F4;border:1px solid #CFE4DF;color:#0E4E44}
.dws-directive{font-size:12.5px;padding:8px 12px;margin:8px 0;border-radius:7px;background:#FEF7EA;border:1px solid #F4DFB6;color:#7C4D00}
.dws-subcard{border:1px solid #E6ECEA;border-radius:8px;padding:11px 13px;margin-bottom:9px;background:#fff}
.dws-muted{color:#687673}
.dws-approve-group{border:1px solid #E5EBE9;border-radius:10px;padding:11px 15px;margin:0 0 10px;background:#fff}
.dws-approve-head{display:flex;align-items:center;gap:9px;cursor:pointer;user-select:none;flex-wrap:wrap}
.dws-rate{font-size:11.5px;color:var(--dws-brand);font-weight:600;font-variant-numeric:tabular-nums;
    background:#EEF6F4;border:1px solid #CFE4DF;border-radius:999px;padding:1px 8px}
.dws-steps-bar{display:flex;align-items:center;gap:10px;margin:0 0 12px;padding:8px 12px;
    background:#F8FAFA;border:1px solid #E6ECEA;border-radius:7px;font-size:12.5px;flex-wrap:wrap}
.dws-steps-bar .cur{color:var(--dws-brand);font-weight:600}
.dws-tabs-sm{display:inline-flex;gap:2px;background:#EFF4F3;padding:2px;border-radius:7px}
.dws-tabs-sm button{border:0;background:transparent;padding:3px 10px;border-radius:5px;font-size:12px;cursor:pointer;color:#556562;font-weight:500;font-family:inherit}
.dws-tabs-sm button.on{background:#fff;color:var(--dws-brand);font-weight:600;box-shadow:0 1px 2px rgba(0,0,0,.06)}

/* ==================== 2.0 两级高交互驾驶舱（一屏 6 区 + 浅色景深画布 + 深蓝青大屏模式） ==================== */
.dws-cockpit{display:flex;flex-direction:column;gap:10px;padding:12px;border-radius:12px;
    background:#F4F7F6;border:1px solid #E1ECE9;transition:background .2s,color .2s}
.dws-ck-topbar{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;
    padding:9px 14px;border:1px solid #E3ECE9;border-radius:10px;background:#FFFFFF;
    box-shadow:0 2px 8px rgba(17,27,25,.04)}
.dws-ck-kpis{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:9px}
@media (max-width:1024px){.dws-ck-kpis{grid-template-columns:repeat(3,minmax(0,1fr))}}
.dws-ck-kpi{padding:10px 13px;border:1px solid #E3ECE9;border-top:3px solid var(--dws-brand);border-radius:9px;
    background:#FFFFFF;box-shadow:0 2px 8px rgba(17,27,25,.04);
    cursor:pointer;text-align:left;font:inherit;display:flex;flex-direction:column;gap:2px;transition:all .14s}
.dws-ck-kpi.acc-brand{border-top-color:#006B5B}
.dws-ck-kpi.acc-bad{border-top-color:#C43228}
.dws-ck-kpi.acc-warn{border-top-color:#D9822B}
.dws-ck-kpi.acc-blue{border-top-color:#2B7A9B}
.dws-ck-kpi.acc-teal{border-top-color:#0E8A75}
.dws-ck-kpi.acc-ok{border-top-color:#16794C}
.dws-ck-kpi.acc-idle{border-top-color:#B8C9C5}
.dws-ck-kpi:hover{border-color:var(--dws-brand);transform:translateY(-1px);box-shadow:0 5px 14px rgba(0,107,91,.09)}
.dws-ck-kpi.on{border-color:var(--dws-brand);background:#EEF6F4;box-shadow:inset 0 -2px 0 var(--dws-brand)}
.dws-ck-kpi-lbl{font-size:11.5px;color:#62726E;font-weight:500}
.dws-ck-kpi-val{font-size:22px;font-weight:700;line-height:1.18;font-variant-numeric:tabular-nums;color:#111B19}
.dws-ck-kpi-val.brand{color:var(--dws-brand)}
.dws-ck-kpi-val.bad{color:#C43228}
.dws-ck-kpi-val.warn{color:#B56A00}
.dws-ck-kpi-sub{font-size:11px;color:#7C8B88}

.dws-ck-grid-mid{display:grid;grid-template-columns:1.18fr 0.92fr 0.9fr;gap:10px}
@media (max-width:1120px){.dws-ck-grid-mid{grid-template-columns:1fr}}
.dws-ck-dock{display:grid;grid-template-columns:0.82fr 1.18fr;gap:10px}
@media (max-width:1024px){.dws-ck-dock{grid-template-columns:1fr}}

.dws-ck-box{border:1px solid #E3ECE9;border-radius:10px;padding:11px 14px;background:#FFFFFF;
    box-shadow:0 2px 8px rgba(17,27,25,.04);
    display:flex;flex-direction:column;min-width:0;position:relative}
.dws-ck-box-hd{display:flex;align-items:center;justify-content:space-between;gap:6px;margin-bottom:6px;flex-wrap:wrap}
.dws-ck-box-t{font-size:13px;font-weight:600;color:#14201E;display:inline-flex;align-items:center;gap:6px}
.dws-ck-dot{width:3px;height:12px;border-radius:2px;background:var(--dws-brand);display:inline-block}

/* 迷你到期日历 */
.dws-cal{display:grid;grid-template-columns:repeat(7,1fr);gap:2px;font-size:11px}
.dws-cal-h{text-align:center;color:#687673;font-size:10.5px;padding:2px 0;font-weight:600}
.dws-cal-d{text-align:center;padding:3.5px 0;border-radius:5px;border:1px solid transparent;line-height:1.25}
.dws-cal-d.today{border-color:var(--dws-brand);font-weight:700;color:var(--dws-brand)}
.dws-cal-d.has{cursor:pointer;background:#FDF1F0;border-color:#F4CECB;color:#A1261E;font-weight:600}
.dws-cal-d.has:hover{background:#FAE3E1}
.dws-cal-d.on{background:var(--dws-brand);color:#fff;border-color:var(--dws-brand)}
.dws-cal-n{font-size:9.5px;color:#C43228;font-weight:700;margin-left:1px}
.dws-cal-d.on .dws-cal-n{color:#fff}

/* 重点任务行动卡 */
.dws-prio-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
@media (max-width:720px){.dws-prio-grid{grid-template-columns:1fr}}
.dws-prio-card{border:1px solid #E3ECE9;border-radius:8px;padding:9px 11px;background:#FAFCFB;
    display:flex;flex-direction:column;justify-content:space-between;gap:6px;transition:border-color .14s}
.dws-prio-card:hover{border-color:var(--dws-brand)}
.dws-prio-title{font-weight:600;font-size:12.5px;color:#14201E;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}

/* 内嵌问答区 */
.dws-ck-qa-ans{padding:9px 11px;background:#F6FBF9;border:1px solid #D5E8E3;border-left:3px solid var(--dws-brand);
    border-radius:7px;font-size:12px;line-height:1.6;color:#182220;max-height:145px;overflow-y:auto}

/* 深蓝/青科技大屏指挥舱模式（[🖥️ 大屏指挥舱模式]，全组件半透明暗色毛玻璃零白块） */
.dws-cockpit.dark{padding:14px;background:linear-gradient(180deg,#07131E 0%,#0A1929 100%);
    border:1px solid #16334D;color:#E2F1F8;--dws-brand:#00E5C3;--dws-brand-dark:#00BFA5;
    box-shadow:0 12px 34px rgba(4,12,22,.42)}
.dws-cockpit.dark .dws-ck-topbar{background:rgba(13,31,48,.88);border-color:#193B58;color:#D8ECF6;box-shadow:0 2px 10px rgba(0,0,0,.24)}
.dws-cockpit.dark .dws-ck-kpi,.dws-cockpit.dark .dws-ck-box{background:rgba(13,31,48,.88);border-color:#193B58;color:#E2F1F8;box-shadow:0 3px 12px rgba(0,0,0,.26)}
.dws-cockpit.dark .dws-ck-kpi.acc-brand{border-top-color:#00E5C3}
.dws-cockpit.dark .dws-ck-kpi.acc-bad{border-top-color:#FF6B6B}
.dws-cockpit.dark .dws-ck-kpi.acc-warn{border-top-color:#FFB74D}
.dws-cockpit.dark .dws-ck-kpi.acc-blue{border-top-color:#29B6F6}
.dws-cockpit.dark .dws-ck-kpi.acc-teal{border-top-color:#1DE9B6}
.dws-cockpit.dark .dws-ck-kpi.acc-ok{border-top-color:#69F0AE}
.dws-cockpit.dark .dws-ck-kpi.acc-idle{border-top-color:#2C4F6E}
.dws-cockpit.dark .dws-ck-kpi:hover{border-color:#00E5C3;background:rgba(0,229,195,.08)}
.dws-cockpit.dark .dws-ck-kpi.on{background:rgba(0,229,195,.14);border-color:#00E5C3}
.dws-cockpit.dark .dws-ck-kpi-lbl,.dws-cockpit.dark .dws-ck-kpi-sub,.dws-cockpit.dark .dws-muted{color:#8AB0C6}
.dws-cockpit.dark .dws-ck-kpi-val,.dws-cockpit.dark .dws-ck-box-t,.dws-cockpit.dark .dws-prio-title{color:#F0F9FF}
.dws-cockpit.dark .dws-ck-kpi-val.brand{color:#00E5C3}
.dws-cockpit.dark .dws-ck-kpi-val.bad{color:#FF6B6B}
.dws-cockpit.dark .dws-ck-kpi-val.warn{color:#FFB74D}
.dws-cockpit.dark .dws-tabs-sm{background:#091724;border:1px solid #193B58}
.dws-cockpit.dark .dws-tabs-sm button{color:#8AB0C6}
.dws-cockpit.dark .dws-tabs-sm button.on{background:#12314B;color:#00E5C3}
.dws-cockpit.dark .dws-prio-card{background:rgba(9,23,36,.85);border-color:#1B3E5C}
.dws-cockpit.dark .dws-prio-card:hover{border-color:#00E5C3}
.dws-cockpit.dark .dws-mini{background:#0F273D;border-color:#234B6E;color:#D8ECF6}
.dws-cockpit.dark .dws-mini:hover:not(:disabled){border-color:#00E5C3;color:#00E5C3;background:rgba(0,229,195,.1)}
.dws-cockpit.dark .dws-mini.pri{background:#00BFA5;border-color:#00E5C3;color:#04151F;font-weight:600}
.dws-cockpit.dark .dws-mini.danger{background:rgba(255,107,107,.15);border-color:rgba(255,107,107,.42);color:#FF9E9E}
.dws-cockpit.dark .dws-in{background:#091724;border-color:#214666;color:#E8F4FA}
.dws-cockpit.dark .dws-ck-qa-ans{background:#091826;border-color:#1D4463;border-left-color:#00E5C3;color:#E2F1F8}
.dws-cockpit.dark .dws-code{background:rgba(16,41,64,.9);color:#7CEEE0;border:1px solid rgba(0,229,195,.2)}
.dws-cockpit.dark .dws-pill.muted{background:rgba(138,176,198,.14);color:#B8D4E6;border-color:rgba(138,176,198,.28)}
.dws-cockpit.dark .dws-pill.info{background:rgba(0,229,195,.14);color:#4FF5DA;border-color:rgba(0,229,195,.34)}
.dws-cockpit.dark .dws-pill.ok{background:rgba(46,213,115,.15);color:#6BE89B;border-color:rgba(46,213,115,.34)}
.dws-cockpit.dark .dws-pill.warn{background:rgba(255,183,77,.16);color:#FFD180;border-color:rgba(255,183,77,.38)}
.dws-cockpit.dark .dws-pill.danger{background:rgba(255,107,107,.16);color:#FF9E9E;border-color:rgba(255,107,107,.42)}
.dws-cockpit.dark .dws-err{background:rgba(255,82,82,.14);border-color:rgba(255,107,107,.38);color:#FFABAB}
.dws-cockpit.dark .dws-info{background:rgba(0,229,195,.12);border-color:rgba(0,229,195,.32);color:#7CEEE0}
.dws-cockpit.dark .dws-empty{color:#7FA6BE;background:rgba(9,23,36,.45);border-radius:8px}
.dws-cockpit.dark .dws-count{background:rgba(138,176,198,.15);color:#B8D4E6}
.dws-cockpit.dark .dws-rate{background:rgba(0,229,195,.13);border-color:rgba(0,229,195,.32);color:#4FF5DA}
.dws-cockpit.dark .dws-cal-h{color:#7FA6BE}
.dws-cockpit.dark .dws-cal-d.has{background:rgba(255,107,107,.16);border-color:rgba(255,107,107,.42);color:#FF9B9B}
.dws-cockpit.dark .dws-cal-d.today{border-color:#00E5C3;color:#00E5C3}
.dws-cockpit.dark .dws-cal-n{color:#FF8A8A}
.dws-cockpit.dark ::-webkit-scrollbar{width:6px;height:6px;background:transparent}
.dws-cockpit.dark ::-webkit-scrollbar-thumb{background:#1D4463;border-radius:999px}
`;

export const LOCALE_MESSAGES = {
    zh: {
        panel: '督办',
        loading: '加载中…',
        needLogin: '需要先登录平台',
        loginPlatform: '登录平台',
        createTask: '新建交办任务',
        catAdmin: '任务类别配置',
        dictAdmin: '一二级分类词库',
        exportLedger: '导出台账 Excel',
        exportWord: '导出 Word',
        allDepts: '全部部门',
        allStatus: '全部环节',
        save: '保存',
        cancel: '取消',
        close: '关闭',
        submit: '提交',
        approve: '通过',
        reject: '退回修改',
        ack: '知晓',
        edit: '配置',
        disabled: '已停用',
        uncategorized: '未分类',
        approvalChain: '审批流转链',
        mrTplDefault: '默认公文模板',
        mrTplAdmin: '月报模板维护',
        mrTplNew: '新建模板',
        mrTplDisabled: '已停用',
        mrTplDisable: '停用',
        mrTplEnable: '启用',
        mrTplDel: '删除',
        mrTplName: '模板名称',
        mrTplSecs: '章节（每行一节）',
        mrTplTable: '附表名称',
        mrTplCols: '列名（逗号分隔）',
        mrTplCats: '限定类别（不选=全部）',
        mrTplAddTable: '新增附表',
        mrTplRmTable: '移除附表',
        mrIssue: '发起本期月报',
        mrSubmit: '确认提交',
        mrReject: '退回重填',
        mrUrge: '催办',
        mAdd: '加入',
        mRemove: '移除',
        mDepts: '承办部门与三角色',
        mNewDept: '新建部门',
        mDeptAdmin: '部门管理员',
        mDeptHead: '部门负责人',
        mDeptLeader: '分管领导',
        mUnset: '（未设）',
        mDisabled: '已停用',
        mDisable: '停用',
        mEnable: '启用',
        mMember: '成员',
        mMove: '调整',
        meRoleInsp: '督办专责',
        meRoleDept: '部门管理员',
        meRoleHead: '部门负责人',
        meRoleMember: '具体执行人',
    },
    en: {
        panel: 'Supervision',
        loading: 'Loading…',
        needLogin: 'Platform sign-in required',
        loginPlatform: 'Sign in',
        createTask: 'New Task',
        catAdmin: 'Categories',
        dictAdmin: 'L1/L2 Dictionary',
        exportLedger: 'Export Excel',
        exportWord: 'Export Word',
        allDepts: 'All Departments',
        allStatus: 'All Stages',
        save: 'Save',
        cancel: 'Cancel',
        close: 'Close',
        submit: 'Submit',
        approve: 'Approve',
        reject: 'Return',
        ack: 'Acknowledge',
        edit: 'Edit',
        disabled: 'Disabled',
        uncategorized: 'Uncategorized',
        approvalChain: 'Approval Chain',
        mrTplDefault: 'Default Template',
        mrTplAdmin: 'Templates',
        mrTplNew: 'New Template',
        mrTplDisabled: 'Disabled',
        mrTplDisable: 'Disable',
        mrTplEnable: 'Enable',
        mrTplDel: 'Delete',
        mrTplName: 'Template Name',
        mrTplSecs: 'Sections',
        mrTplTable: 'Table Name',
        mrTplCols: 'Columns',
        mrTplCats: 'Categories',
        mrTplAddTable: 'Add Table',
        mrTplRmTable: 'Remove Table',
        mrIssue: 'Issue Month',
        mrSubmit: 'Submit',
        mrReject: 'Return',
        mrUrge: 'Urge',
        mAdd: 'Add',
        mRemove: 'Remove',
        mDepts: 'Departments & Roles',
        mNewDept: 'New Dept',
        mDeptAdmin: 'Dept Admin',
        mDeptHead: 'Dept Head',
        mDeptLeader: 'Lead Leader',
        mUnset: '(Unset)',
        mDisabled: 'Disabled',
        mDisable: 'Disable',
        mEnable: 'Enable',
        mMember: 'Member',
        mMove: 'Move',
        meRoleInsp: 'Inspector',
        meRoleDept: 'Dept Admin',
        meRoleHead: 'Dept Head',
        meRoleMember: 'Member',
    },
};
